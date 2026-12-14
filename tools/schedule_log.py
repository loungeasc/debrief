#!/usr/bin/env python3
"""Registo de alterações de uma época provisória (OCS).

Compara a versão nova do resumo (tools/schedule.py) com a anterior e acrescenta uma entrada ao registo («log»),
que viaja no próprio JSON da época e aparece no Debrief em Schedule → «Ver alterações».

Uso: python3 -I tools/schedule_log.py anterior.json novo.json [--nota "texto"] > novo_com_log.json
     (sem anterior: python3 -I tools/schedule_log.py - novo.json → só a entrada da primeira versão)
"""
import json, re, sys, datetime as dt

MES = {m: i for i, m in enumerate(['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'], 1)}

def when(d):  # OPOS27_14DEC26_1049.csv → 2026-12-14T10:49
    m = re.search(r'_(\d\d)([A-Z]{3})(\d\d)_(\d\d)(\d\d)', d.get('file', ''))
    if m: return f'20{m.group(3)}-{MES[m.group(2)]:02d}-{m.group(1)}T{m.group(4)}:{m.group(5)}'
    return (d.get('at') or '')[:16]

def tot(d):
    reg = [r for r in d['r'] if not r.get('p')]
    return {'wf': sum(r['w'] for r in reg), 'ms': sum(r.get('m', r['w']) for r in reg), 'mv': sum(r['t'] for r in d['r']), 's': sum(r['s'] for r in d['r']),
            'dest': len({r['a'] for r in reg}), 'cias': len({r['c'] for r in reg})}

def by_route(d):
    o = {}
    for r in d['r']:
        k = (r['a'], r['c']); x = o.setdefault(k, {'wf': 0, 'mv': 0, 'reg': False})
        x['mv'] += r['t']
        if not r.get('p'): x['wf'] += r['w']; x['reg'] = True
    return o

def entry(prev, new, nota=''):
    ap = {**(prev or {}).get('ap', {}), **new['ap']}; al = {**(prev or {}).get('al', {}), **new['al']}
    name = lambda a, c: [a, c, (ap.get(a) or [a])[0], (al.get(c) or [c])[0]]
    e = {'at': when(new), 'file': new.get('file', ''), 'tot': tot(new), 'slots': new.get('slots', {})}
    if nota: e['nota'] = nota
    if not prev: e['first'] = 1; return e
    e['prev'] = prev.get('file', ''); pt = tot(prev); e['d'] = {k: e['tot'][k] - pt[k] for k in pt}
    a, b = by_route(prev), by_route(new)
    e['novas'] = sorted([name(*k) + [b[k]['wf'], b[k]['mv']] for k in b if k not in a], key=lambda x: -x[5])
    e['saem'] = sorted([name(*k) + [a[k]['wf'], a[k]['mv']] for k in a if k not in b], key=lambda x: -x[5])
    both = [k for k in a if k in b]
    e['wf'] = sorted([name(*k) + [a[k]['wf'], b[k]['wf'], a[k]['mv'], b[k]['mv']] for k in both if a[k]['wf'] != b[k]['wf']], key=lambda x: -abs(x[5] - x[4]))
    # mesmas WF mas com mais ou menos movs na época (período, dias soltos, chegadas)
    e['mv'] = sorted([name(*k) + [a[k]['mv'], b[k]['mv']] for k in both if a[k]['wf'] == b[k]['wf'] and abs(a[k]['mv'] - b[k]['mv']) >= 20], key=lambda x: -abs(x[5] - x[4]))
    return e

if __name__ == '__main__':
    args = sys.argv[1:]; nota = ''
    if '--nota' in args: i = args.index('--nota'); nota = args[i + 1]; del args[i:i + 2]
    prev = None if args[0] == '-' else json.load(open(args[0]))
    new = json.load(open(args[1]))
    log = list((prev or {}).get('log', []))
    e = entry(prev, new, nota)
    log = [x for x in log if x.get('file') != e['file']] + [e]
    new['log'] = log
    json.dump(new, sys.stdout, ensure_ascii=False, separators=(',', ':'))
