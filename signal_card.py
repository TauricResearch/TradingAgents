# -*- coding: utf-8 -*-
"""Compact Persian signal card: one readable screen, one line per agent, vote and debate.

Pure formatting. No network, no model call, no new dependency.
"""
from __future__ import annotations

BAR = '━━━━━━━━━━━━━━━━━━'
MAX_CHARS = 3500  # fits one ntfy message

SIDE_FA = {'BUY': '🟢 خرید', 'SELL': '🔴 فروش', 'HOLD': '🟡 خنثی'}
ENGINE_ICON = {'anthropic': '🟣', 'google': '🔵', 'openai': '⚪', 'xai': '⚫'}
FA_DIGITS = str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹')


def fa(text):
    """ASCII digits to Persian digits (for Persian text only, never for code or links)."""
    return str(text).translate(FA_DIGITS)


def price(value, digits=2):
    return f'{value:,.{digits}f}'


def short(text, limit=110):
    text = ' '.join(str(text or '').split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def vote(agents):
    """Count the sides of the engines that answered. Tie goes to HOLD."""
    counts = {'BUY': 0, 'SELL': 0, 'HOLD': 0}
    for agent in agents:
        if agent.get('ok') and agent.get('side') in counts:
            counts[agent['side']] += 1
    top = max(counts.values()) if any(counts.values()) else 0
    winners = [side for side, n in counts.items() if n == top and n > 0]
    result = winners[0] if len(winners) == 1 else 'HOLD'
    return counts, result


def build_card(asset, label, timeframe, side, score, rank, levels, agents, debate,
               tehran_time, source, mode_note=''):
    """Return the card as one string.

    side:    'BUY' | 'SELL' | 'HOLD' (final decision)
    levels:  dict(entry, sl, tp1, tp2) or None when no entry is issued
    agents:  [{'engine': 'anthropic', 'name': 'Claude', 'side': 'SELL', 'ok': True,
               'opinion': 'one line of expert view'}, ...]
    debate:  [{'role': '🐂 گاو', 'point': 'short line'}, ...]  bull, bear, judge
    """
    counts, result = vote(agents)
    lines = [BAR, f'🚨 {label} | {asset} · {timeframe}', BAR,
             f'{rank} · امتیاز {fa(score)}/100',
             f'🧭 نتیجه نهایی: {SIDE_FA.get(side, side)}',
             f'🕒 {fa(tehran_time)} تهران · {source}', '']

    if levels:
        lines += [f"🎯 ورود: {price(levels['entry'])}",
                  f"🛑 حد ضرر: {price(levels['sl'])}",
                  f"🥇 TP1: {price(levels['tp1'])}  (۱:۱٫۵)",
                  f"🥈 TP2: {price(levels['tp2'])}  (۱:۲٫۵)"]
    else:
        lines.append('⛔ ورود صادر نشد (بازار بسته، داده قدیمی یا قیمت جابه‌جا شده)')
    lines.append('')

    lines.append(BAR)
    lines.append('🧠 نظر ایجنت‌ها')
    for agent in agents:
        icon = ENGINE_ICON.get(agent.get('engine'), '•')
        name = agent.get('name', agent.get('engine', '?'))
        if not agent.get('ok'):
            lines.append(f"{icon} {name}: ❌ جواب نداد ({short(agent.get('error', ''), 60)})")
            continue
        verdict = SIDE_FA.get(agent.get('side'), agent.get('side'))
        lines.append(f"{icon} {name} · {verdict}")
        if agent.get('opinion'):
            lines.append(f"   └ {short(agent['opinion'])}")
    lines.append('')

    lines.append(BAR)
    lines.append('🗳 رأی‌گیری')
    lines.append(f"🟢 خرید {fa(counts['BUY'])}   🔴 فروش {fa(counts['SELL'])}   🟡 خنثی {fa(counts['HOLD'])}")
    lines.append(f"نتیجه رأی: {SIDE_FA.get(result, result)}")
    lines.append('')

    if debate:
        lines.append(BAR)
        lines.append('⚖️ میز مناظره')
        for row in debate:
            lines.append(f"{row.get('role', '')}: {short(row.get('point', ''), 150)}")
        lines.append('')

    lines.append(BAR)
    lines.append('⚠️ تحلیل است، سیگنال قطعی نیست. مدیریت ریسک رعایت شود.')
    if mode_note:
        lines.append(short(mode_note, 120))

    # One blank line between every line of the card, for readability on phones.
    card = '\n\n'.join(line for line in lines if line != '')
    if len(card) > MAX_CHARS:
        card = card[:MAX_CHARS - 2].rstrip() + ' …'
    return card
