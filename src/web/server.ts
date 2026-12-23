// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import type { Mode } from "../contracts/index.js";
import type { Session } from "../engine/index.js";

const BODY_LIMIT = 64 * 1024;
const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "::1"]);

export type WebModel = { id: string; label: string };
export type WebRuntime = {
  session: Pick<Session, "ask">;
  model: string;
  models: WebModel[];
  agents: string[];
  selectModel(model: string): Promise<void>;
};

export function createWebServer(runtime: WebRuntime): Server {
  const server = createServer((request, response) => {
    void route(request, response, runtime);
  });
  server.headersTimeout = 10_000;
  server.requestTimeout = 30_000;
  return server;
}

async function route(request: IncomingMessage, response: ServerResponse, runtime: WebRuntime): Promise<void> {
  if (!isLocalRequest(request)) {
    sendJson(response, 403, { error: "This local-only interface accepts loopback requests only." });
    return;
  }
  setSecurityHeaders(response);

  if (request.method === "GET" && request.url === "/") {
    response.writeHead(200, { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" });
    response.end(PAGE);
    return;
  }
  if (request.method === "GET" && request.url === "/api/status") {
    sendJson(response, 200, {
      model: runtime.model,
      models: runtime.models,
      agents: runtime.agents,
    });
    return;
  }
  if (request.method === "POST" && request.url === "/api/model") {
    try {
      const body = await readJson(request);
      if (typeof body.model !== "string" || !runtime.models.some((model) => model.id === body.model)) {
        sendJson(response, 400, { error: "Choose a model available in this session." });
        return;
      }
      await runtime.selectModel(body.model);
      runtime.model = body.model;
      sendJson(response, 200, { model: runtime.model });
    } catch (error) {
      sendJson(response, 400, { error: errorMessage(error) });
    }
    return;
  }
  if (request.method === "POST" && request.url === "/api/turn") {
    await streamTurn(request, response, runtime);
    return;
  }
  sendJson(response, 404, { error: "Not found." });
}

async function streamTurn(
  request: IncomingMessage,
  response: ServerResponse,
  runtime: WebRuntime,
): Promise<void> {
  let turn: ReturnType<WebRuntime["session"]["ask"]> | undefined;
  try {
    const body = await readJson(request);
    if (typeof body.question !== "string" || !body.question.trim() || body.question.length > 12_000) {
      sendJson(response, 400, { error: "Enter a question of 1 to 12,000 characters." });
      return;
    }
    const mode: Mode = body.mode === "plan" ? "plan" : "auto";
    turn = runtime.session.ask(body.question.trim(), { mode });
    response.writeHead(200, {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-store",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no",
    });
    response.flushHeaders();
    response.on("close", () => {
      if (!response.writableEnded) turn?.cancel();
    });

    for await (const envelope of turn.events) {
      if (envelope.event.type === "model.reasoning.delta") continue;
      await writeSse(response, "event", envelope);
    }
    const outcome = await turn.outcome;
    await writeSse(response, "outcome", {
      status: outcome.status,
      answer: outcome.answer,
      durationMs: outcome.durationMs,
      usage: outcome.usage,
      error: outcome.error?.message,
    });
    response.end();
  } catch (error) {
    if (response.headersSent) {
      if (!response.destroyed) {
        await writeSse(response, "error", { error: errorMessage(error) }).catch(() => {});
        response.end();
      }
    } else sendJson(response, 400, { error: errorMessage(error) });
    turn?.cancel();
  }
}

async function readJson(request: IncomingMessage): Promise<Record<string, unknown>> {
  const contentType = request.headers["content-type"]?.split(";", 1)[0]?.trim();
  if (contentType !== "application/json") throw new Error("Send a JSON request.");
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of request) {
    const buffer = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    size += buffer.length;
    if (size > BODY_LIMIT) throw new Error("Request body is too large.");
    chunks.push(buffer);
  }
  const value: unknown = JSON.parse(Buffer.concat(chunks).toString("utf8"));
  if (typeof value !== "object" || value === null || Array.isArray(value))
    throw new Error("Send a JSON object.");
  return value as Record<string, unknown>;
}

function isLocalRequest(request: IncomingMessage): boolean {
  const address = request.socket.remoteAddress?.replace(/^::ffff:/, "");
  if (address !== "127.0.0.1" && address !== "::1") return false;
  const host = request.headers.host;
  if (!host) return false;
  let hostname: string;
  try {
    hostname = new URL(`http://${host}`).hostname.replace(/^\[|\]$/g, "");
  } catch {
    return false;
  }
  if (!LOOPBACK_HOSTS.has(hostname)) return false;
  const origin = request.headers.origin;
  if (!origin) return true;
  try {
    const url = new URL(origin);
    return (
      url.protocol === "http:" &&
      LOOPBACK_HOSTS.has(url.hostname.replace(/^\[|\]$/g, "")) &&
      url.host === host
    );
  } catch {
    return false;
  }
}

function sendJson(response: ServerResponse, status: number, body: unknown): void {
  if (response.headersSent || response.destroyed) return;
  response.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
  });
  response.end(JSON.stringify(body));
}

function setSecurityHeaders(response: ServerResponse): void {
  response.setHeader("X-Content-Type-Options", "nosniff");
  response.setHeader("Referrer-Policy", "no-referrer");
  response.setHeader("X-Frame-Options", "DENY");
  response.setHeader(
    "Content-Security-Policy",
    "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
  );
}

function writeSse(response: ServerResponse, event: string, value: unknown): Promise<void> {
  if (response.destroyed) return Promise.reject(new Error("Connection closed."));
  const frame = `event: ${event}\ndata: ${JSON.stringify(value)}\n\n`;
  if (response.write(frame)) return Promise.resolve();
  return new Promise((resolve, reject) => {
    response.once("drain", resolve);
    response.once("close", () => reject(new Error("Connection closed.")));
    response.once("error", reject);
  });
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

const PAGE = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>TradingAgents · Research workspace</title>
<style>
:root{color-scheme:dark;--bg:#0b0f12;--panel:#11181c;--panel2:#151e22;--line:#26343a;--muted:#91a19e;--text:#e5ece8;--green:#63d6a2;--blue:#85b9e8;--amber:#e5bd74;--red:#ed8383}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 18% 0%,#13231f 0,transparent 36%),var(--bg);color:var(--text);font:14px/1.5 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}
button,select,textarea{font:inherit;color:inherit}button{cursor:pointer}.shell{max-width:1540px;margin:auto;padding:20px;min-height:100vh;display:flex;flex-direction:column;gap:16px}
header{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid var(--line);padding:4px 2px 17px}.brand{display:flex;align-items:center;gap:12px}.mark{width:36px;height:36px;border:1px solid #35624f;border-radius:11px;display:grid;place-items:center;color:var(--green);font-size:19px;background:#102019}.brand strong{letter-spacing:.02em}.eyebrow,.subtle{font-size:12px;color:var(--muted)}.top-actions{display:flex;align-items:center;gap:10px}.select{background:var(--panel2);border:1px solid var(--line);border-radius:8px;padding:8px 11px;max-width:270px}.local{color:var(--green);font-size:12px;display:flex;gap:7px;align-items:center}.dot{width:7px;height:7px;border-radius:50%;background:var(--green);box-shadow:0 0 12px #63d6a280}
.layout{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(390px,.95fr);gap:16px;flex:1;min-height:0}.column{display:flex;flex-direction:column;gap:16px;min-height:0}.card{background:linear-gradient(145deg,#131b1f,#101619);border:1px solid var(--line);border-radius:13px;overflow:hidden}.card-head{padding:14px 16px;border-bottom:1px solid var(--line);display:flex;align-items:center;justify-content:space-between}.card-head h2{font-size:13px;margin:0;font-weight:650;letter-spacing:.02em}.card-body{padding:14px 16px}.graph-card{min-height:300px;flex:0 0 44%}.graph-wrap{height:250px;padding:8px 12px 12px}.graph{width:100%;height:100%;overflow:visible}.edge{stroke:#2d4144;stroke-width:1.2}.node{fill:#151f23;stroke:#34464a;stroke-width:1.3}.node.main{fill:#123326;stroke:#44966d}.node.active{stroke:var(--green);filter:drop-shadow(0 0 8px #63d6a270)}.node.done{stroke:#476e5e}.node.failed{stroke:var(--red)}.node-label{fill:#dce7e1;font-size:12px;text-anchor:middle}.node-status{fill:var(--muted);font-size:10px;text-anchor:middle}.agent-symbol{fill:var(--green);font-size:12px;text-anchor:middle}
.lower{display:grid;grid-template-columns:1fr 1fr;gap:16px;min-height:190px;flex:1}.list{overflow:auto;max-height:270px}.event-row{border-bottom:1px solid #202b2f;padding:9px 0;display:grid;grid-template-columns:62px 1fr;gap:8px}.event-time{color:#71827e;font:11px ui-monospace,monospace}.event-title{font-size:12px;color:#cbd8d1}.event-detail{font-size:11px;color:var(--muted);margin-top:3px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:110px;overflow:auto}.status-pill{font-size:10px;padding:3px 7px;border-radius:20px;background:#1a2828;color:var(--green)}
.chat-card{display:flex;flex-direction:column;min-height:660px}.chat-log{padding:16px;display:flex;flex-direction:column;gap:14px;overflow:auto;flex:1}.empty{margin:auto;max-width:390px;text-align:center;color:var(--muted)}.empty-symbol{font-size:27px;color:var(--green);margin-bottom:10px}.bubble{max-width:95%;white-space:pre-wrap;overflow-wrap:anywhere}.bubble.user{align-self:flex-end;background:#173028;border:1px solid #294f3d;border-radius:12px 12px 3px 12px;padding:10px 13px}.bubble.assistant{align-self:flex-start;border-left:2px solid #436f5b;padding:2px 0 2px 13px;width:100%}.answer-text{white-space:pre-wrap}.sources{margin-top:14px;border-top:1px solid var(--line);padding-top:10px}.sources h3{font-size:11px;color:var(--muted);margin:0 0 7px;text-transform:uppercase;letter-spacing:.08em}.source{font-size:11px;color:#b9c9c1;padding:3px 0;overflow-wrap:anywhere}.report{margin-top:10px}.report summary{font-size:11px;color:var(--blue);cursor:pointer}.report pre{white-space:pre-wrap;overflow-wrap:anywhere;color:#b8c8c0;font:12px/1.5 ui-monospace,monospace}.composer{border-top:1px solid var(--line);padding:12px;display:flex;gap:10px;align-items:flex-end}.composer textarea{flex:1;resize:vertical;min-height:70px;max-height:180px;background:#0d1316;border:1px solid #2c3a3f;border-radius:10px;padding:11px;outline:none}.composer textarea:focus{border-color:#4a8f6c}.button{border:1px solid #387554;background:#1b553a;color:#e3f5ea;border-radius:9px;padding:9px 14px}.button:hover{background:#236849}.button:disabled{opacity:.48;cursor:default}.ghost{border:1px solid var(--line);background:#121a1e;border-radius:8px;padding:7px 10px;font-size:11px;color:#c4d2cc}.chat-tools{display:flex;align-items:center;gap:8px}.chat-tools select{background:#11191c;border:1px solid var(--line);border-radius:7px;padding:6px 8px;font-size:11px}.notice{color:var(--amber);font-size:12px;padding:8px 12px}.stream-cursor:after{content:"";display:inline-block;width:6px;height:14px;background:var(--green);margin-left:3px;vertical-align:-2px;animation:blink 1s steps(2) infinite}@keyframes blink{50%{opacity:0}}
@media(max-width:900px){.layout{grid-template-columns:1fr}.chat-card{min-height:540px}.graph-card{min-height:280px}.lower{min-height:180px}}@media(max-width:560px){.shell{padding:12px}.top-actions{gap:6px}.select{max-width:160px}.lower{grid-template-columns:1fr}.graph-wrap{height:220px}.chat-card{min-height:560px}}
</style></head>
<body><main class="shell">
<header><div class="brand"><div class="mark">✳</div><div><strong>TradingAgents</strong><div class="eyebrow">Research workspace · local session</div></div></div><div class="top-actions"><span class="local"><i class="dot"></i>LOCAL ONLY</span><select id="model" class="select" aria-label="Model"></select></div></header>
<div class="layout"><section class="column">
<article class="card graph-card"><div class="card-head"><h2>AGENT GRAPH</h2><span id="graph-status" class="status-pill">Ready</span></div><div class="graph-wrap"><svg id="graph" class="graph" viewBox="0 0 720 240" role="img" aria-label="Research agent graph"></svg></div></article>
<div class="lower"><article class="card"><div class="card-head"><h2>LIVE TIMELINE</h2><span id="event-count" class="subtle">0 events</span></div><div id="timeline" class="card-body list"></div></article>
<article class="card"><div class="card-head"><h2>AGENT REPORTS</h2><span class="subtle">This turn</span></div><div id="reports" class="card-body list"><div class="subtle">Specialist findings will appear here.</div></div></article></div>
</section><section class="card chat-card"><div class="card-head"><h2>RESEARCH CHAT</h2><div class="chat-tools"><select id="mode" aria-label="Research mode"><option value="auto">Auto research</option><option value="plan">Plan mode</option></select><button id="export" class="ghost" type="button">Export report</button></div></div><div id="notice"></div><div id="chat" class="chat-log"><div id="welcome" class="empty"><div class="empty-symbol">◈</div><strong>Ask a research question</strong><p>TradingAgents will coordinate specialist agents, gather source-backed evidence, and stream the work here.</p></div></div><form id="form" class="composer"><textarea id="question" placeholder="Research a company, market, portfolio, or financial question…" aria-label="Research question"></textarea><button id="send" class="button" type="submit">Run research</button></form></section></div></main>
<script>
const $=id=>document.getElementById(id), state={model:"",agents:[],agentLabels:new Map(),messages:[],statuses:new Map(),events:0,busy:false};
const escText=(node,value)=>{node.textContent=String(value??"")};
function svg(tag,attrs={}){const node=document.createElementNS("http://www.w3.org/2000/svg",tag);for(const [k,v] of Object.entries(attrs))node.setAttribute(k,String(v));return node}
function drawGraph(){const g=$("graph");g.replaceChildren();const all=["Main Research Agent",...state.agents], root={x:360,y:52}, count=state.agents.length, coords=state.agents.map((_,i)=>({x:360+(i-(count-1)/2)*Math.min(190,570/Math.max(count-1,1)),y:174}));
coords.forEach(p=>g.append(svg("line",{x1:root.x,y1:root.y+21,x2:p.x,y2:p.y-20,class:"edge"})));
all.forEach((name,i)=>{const p=i?coords[i-1]:root, key=i?name:"main", status=state.statuses.get(key)||"idle", group=svg("g");
group.append(svg("circle",{cx:p.x,cy:p.y,r:i?20:22,class:"node "+(i?"":"main")+" "+status}));
const symbol=svg("text",{x:p.x,y:p.y+4,class:"agent-symbol"});symbol.textContent=i?"◇":"✳";group.append(symbol);
const label=svg("text",{x:p.x,y:p.y+39,class:"node-label"});label.textContent=name.length>24?name.slice(0,22)+"…":name;group.append(label);
const sub=svg("text",{x:p.x,y:p.y+54,class:"node-status"});sub.textContent=status==="active"?"Working":status==="done"?"Complete":status==="failed"?"Failed":"Ready";group.append(sub);g.append(group)});}
function row(title,detail="",time=new Date()){const item=document.createElement("div");item.className="event-row";const stamp=document.createElement("span");stamp.className="event-time";stamp.textContent=time.toLocaleTimeString();const body=document.createElement("div");const heading=document.createElement("div");heading.className="event-title";heading.textContent=title;body.append(heading);if(detail){const text=document.createElement("div");text.className="event-detail";text.textContent=detail;body.append(text)}item.append(stamp,body);$("timeline").prepend(item);state.events++;$("event-count").textContent=state.events+" events"}
function addBubble(kind){$("welcome")?.remove();const b=document.createElement("article");b.className="bubble "+kind;const text=document.createElement("div");text.className=kind==="assistant"?"answer-text stream-cursor":"";
b.append(text);$("chat").append(b);$("chat").scrollTop=$("chat").scrollHeight;const record={kind,text:b,content:text.value||""};state.messages.push(record);return record}
function sourceList(sources){if(!sources?.length)return;const box=document.createElement("section");box.className="sources";const title=document.createElement("h3");title.textContent="Sources";box.append(title);sources.forEach(source=>{const line=document.createElement("div");line.className="source";line.textContent="["+String(source.n)+"] "+[source.tool,source.label,source.source,source.asOf&&"as of "+source.asOf].filter(Boolean).join(" · ");box.append(line)});return box}
function report(name,text){const wrap=document.createElement("details");wrap.className="report";const summary=document.createElement("summary");summary.textContent=name+" report";const pre=document.createElement("pre");pre.textContent=text;wrap.append(summary,pre);$("reports").append(wrap)}
function handleEnvelope(envelope,answer){const e=envelope.event, agent=e.agent, run=envelope.run||"";
if(e.type==="turn.started"){state.statuses.set("main","active");$("graph-status").textContent="Researching";row("Research started",e.question)}
else if(e.type==="agent.started"){const name=e.label||agent;state.agentLabels.set(agent,name);state.statuses.set(name,"active");row(name+" started",e.tier+" · "+e.model);drawGraph()}
else if(e.type==="agent.completed"||e.type==="agent.capped"){const name=state.agentLabels.get(run.split(".")[1])||run.split(".")[1]||"Agent";state.statuses.set(name,e.type==="agent.completed"?"done":"failed");if(e.report)report(name,e.report);row(name+" "+(e.type==="agent.completed"?"completed":"capped"),e.report||"");drawGraph()}
else if(e.type==="agent.failed"){const name=state.agentLabels.get(run.split(".")[1])||agent||"Agent";state.statuses.set(name,"failed");row(name+" failed",e.error?.message||"");drawGraph()}
else if(e.type==="model.text.delta"){answer.content+=e.text;escText(answer.text,answer.content);$("chat").scrollTop=$("chat").scrollHeight}
else if(e.type==="tool.called"){row("Tool · "+e.name,e.label||"")}
else if(e.type==="tool.completed"){row("Result · "+e.name,e.summary+(e.source?" · "+e.source:""))}
else if(e.type==="tool.failed"){row("Tool failed · "+e.call,e.error?.message||"")}
else if(e.type==="plan.updated"){row("Research plan",e.steps.map(s=>s.status.toUpperCase()+" · "+s.text).join("\\n"))}
else if(e.type==="notice"){row(e.level==="error"?"Notice":"Update",e.text)}
else if(e.type==="turn.completed"){state.statuses.set("main","done");const numbers=new Map((e.sources||[]).map(source=>[source.id,source.n]));answer.content=e.answer.replace(/\\[(e\\d+)\\]/g,(match,id)=>numbers.has(id)?"["+numbers.get(id)+"]":"");escText(answer.text,answer.content);answer.sources=sourceList(e.sources);if(answer.sources)answer.text.parentElement.append(answer.sources);$("graph-status").textContent="Complete";row("Answer ready",e.durationMs?Math.round(e.durationMs/1000)+"s":"")}
else if(e.type==="turn.failed"){state.statuses.set("main","failed");$("graph-status").textContent="Failed";row("Turn failed",e.error?.message||"")}
else if(e.type==="turn.cancelled"){state.statuses.set("main","idle");$("graph-status").textContent="Cancelled";row("Research cancelled")}
}
async function consumeSse(response,answer){const reader=response.body.getReader(),decoder=new TextDecoder();let buffer="";while(true){const {value,done}=await reader.read();buffer+=decoder.decode(value||new Uint8Array(),{stream:!done});let at;while((at=buffer.indexOf("\\n\\n"))>=0){const block=buffer.slice(0,at);buffer=buffer.slice(at+2);let type="message",data="";for(const line of block.split("\\n")){if(line.startsWith("event: "))type=line.slice(7);if(line.startsWith("data: "))data+=line.slice(6)}if(!data)continue;const value=JSON.parse(data);if(type==="event")handleEnvelope(value,answer);else if(type==="outcome"){if(value.status!=="completed"&&value.status!=="capped"&&value.status!=="cancelled")$("notice").textContent=value.error||"Research did not complete.";else if(value.status==="capped")$("notice").textContent="Stopped at the configured research limit.";if(!answer.content&&value.answer){answer.content=value.answer;escText(answer.text,answer.content)} }else if(type==="error")$("notice").textContent=value.error||"Request failed."}if(done)break}}
function renderModels(data){state.model=data.model;state.agents=data.agents||[];const select=$("model");select.replaceChildren();(data.models||[]).forEach(item=>{const option=document.createElement("option");option.value=item.id;option.textContent=item.label;select.append(option)});select.value=state.model;drawGraph()}
async function start(){const response=await fetch("/api/status");if(!response.ok)throw new Error("Unable to load session.");renderModels(await response.json())}
$("model").addEventListener("change",async event=>{const select=event.currentTarget,previous=state.model;select.disabled=true;try{const response=await fetch("/api/model",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({model:select.value})}),data=await response.json();if(!response.ok)throw new Error(data.error||"Model could not be selected.");state.model=data.model;row("Model changed",state.model)}catch(error){select.value=previous;$("notice").textContent=error.message}finally{select.disabled=false}});
$("form").addEventListener("submit",async event=>{event.preventDefault();if(state.busy)return;const input=$("question"),question=input.value.trim();if(!question)return;state.busy=true;$("send").disabled=true;$("notice").textContent="";state.events=0;state.statuses.clear();$("timeline").replaceChildren();$("reports").replaceChildren();$("reports").innerHTML='<div class="subtle">Specialist findings will appear here.</div>';drawGraph();const user=addBubble("user");escText(user.text,question);const answer=addBubble("assistant");input.value="";try{const response=await fetch("/api/turn",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question,mode:$("mode").value})});if(!response.ok){const data=await response.json();throw new Error(data.error||"Could not start research.")}await consumeSse(response,answer)}catch(error){$("notice").textContent=error.message;row("Request failed",error.message)}finally{answer.text.classList.remove("stream-cursor");state.busy=false;$("send").disabled=false;drawGraph()}});
$("export").addEventListener("click",()=>{const text=state.messages.map(m=>(m.kind==="user"?"## Question":"## Research answer")+"\\n\\n"+m.text.innerText).join("\\n\\n");const blob=new Blob([text+"\\n"],{type:"text/markdown"});const link=document.createElement("a");link.href=URL.createObjectURL(blob);link.download="tradingagents-report.md";link.click();URL.revokeObjectURL(link.href)});
start().catch(error=>{$("notice").textContent=error.message});
</script></body></html>`;
