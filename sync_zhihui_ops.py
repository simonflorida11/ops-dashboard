#!/usr/bin/env python3
"""从免登录新看板 https://zhihui-ops.zhilingtech.com/ 只读抓取视频流量数据，
写入 index.html 的 <script id="source-data"> 数据块 videoFlow.zhihuiOps。

只发 GET / 和 POST /init、POST /preview（只读查询），不调用 /save。
只改数据块：videoFlow.zhihuiOps 整体替换；videoFlow.days 里补上 2026-12-16 至新看板 today
之间缺少的日期（posts/plays/likes/comments/shares 为 null，源站没有这些账号级快照），
让日期选择器能选到这些日期。其它字段一律不动。

用法：
  python3 sync_zhihui_ops.py              # 抓取并写入 index.html
  python3 sync_zhihui_ops.py --dry-run    # 抓取并打印汇总，不写文件
  python3 sync_zhihui_ops.py --from-file preview.json --init-file init.json   # 用已存的响应写入
  python3 sync_zhihui_ops.py --save-dir /workspace/capXXXX                    # 同时保存原始响应
"""
import argparse, json, re, sys, urllib.request
from datetime import date, timedelta
from pathlib import Path

BASE = 'https://zhihui-ops.zhilingtech.com'
HERE = Path(__file__).resolve().parent
INDEX = HERE / 'index.html'
PAT = re.compile(r'(<script id="source-data" type="application/json">)(.*?)(</script>)', re.S)
DISPLAY_FROM = '2026-12-16'   # 这一天起页面改用新看板口径；之前保留旧版逐帖快照
FROM = '2026-11-16'


def http(path, body=None, token=None):
    headers = {'User-Agent': 'ops-dashboard-sync'}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers['Content-Type'] = 'application/json'
        headers['X-Report-Token'] = token
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method='POST' if body is not None else 'GET')
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read().decode('utf-8')


def default_rules(groups):
    """与新看板 app.js 相同的默认规则：启用且非测试的「负责人（产品）」项目组。"""
    rules = []
    for g in groups:
        if not g.get('active') or '测试' in g['name']:
            continue
        m = re.match(r'^(.+?)[（(](.+)[）)]$', g['name'])
        if not m:
            continue
        owner, label = m.group(1), m.group(2)
        prod = next((p for p in ('C20', 'E40', '水培') if p in label), 'E40' if '冲牙器' in label else None)
        if prod:
            rules.append({'group': g['id'], 'owner': owner, 'product': prod, 'since': FROM, 'tag': ''})
    return rules


def fetch():
    home = http('/')
    m = re.search(r'<meta name="report-token" content="([^"]+)"', home)
    if not m:
        raise SystemExit('首页没有 report-token')
    token = m.group(1)
    init = json.loads(http('/init', {}, token))
    schemes = init.get('schemes') or {}
    last = (schemes.get('items') or {}).get(schemes.get('last') or '')
    if last and last.get('rules'):
        cfg = dict(last)
        cfg['to'] = init['today'] if cfg.get('rolling', True) else cfg.get('to', init['today'])
    else:
        cfg = {'from': FROM, 'to': init['today'], 'rolling': True, 'group': '', 'product': '', 'owner': '',
               'rules': default_rules(init['groups'])}
    preview = json.loads(http('/preview', cfg, token))
    return init, cfg, preview


def build(init, preview):
    data = preview['data']
    records = data['records']
    days = sorted({r['d'] for r in records})
    return {
        'source': BASE + '/',
        'asof': data['meta'].get('asof'),
        'from': FROM,
        'to': init['today'],
        'displayFrom': DISPLAY_FROM,
        'records': records,
        'videos': data.get('videos', []),
        'pending': data.get('pending', []),
        'accounts': data.get('accounts', []),
        'warnings': preview.get('warnings', {}),
        'meta': data.get('meta', {}),
        'recordDays': [days[0], days[-1]] if days else [],
    }


def summarize(z):
    out = {}
    for prod in ('E40', 'C20', '水培', '未归属', 'ALL'):
        rs = [r for r in z['records'] if prod == 'ALL' or r['prod'] == prod]
        t = {k: sum((r.get(k) or 0) for r in rs) for k in ('posted', 'views', 'l3', 'l3v', 'l2', 'zero')}
        t['belowPosts'] = t['posted'] - t['l3']
        t['belowPlays'] = t['views'] - t['l3v']
        out[prod] = t
    out['videos'] = len(z['videos'])
    out['pending'] = len(z['pending'])
    out['accounts'] = len(z['accounts'])
    return out


def daterange(a, b):
    d, end = date.fromisoformat(a), date.fromisoformat(b)
    while d <= end:
        yield d.isoformat()
        d += timedelta(days=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--from-file')
    ap.add_argument('--init-file')
    ap.add_argument('--save-dir')
    ap.add_argument('--index', default=str(INDEX))
    a = ap.parse_args()
    if a.from_file:
        preview = json.loads(Path(a.from_file).read_text(encoding='utf-8'))
        init = json.loads(Path(a.init_file).read_text(encoding='utf-8'))
        cfg = None
    else:
        init, cfg, preview = fetch()
    if a.save_dir:
        sd = Path(a.save_dir); sd.mkdir(parents=True, exist_ok=True)
        (sd / 'zhihui_init.json').write_text(json.dumps(init, ensure_ascii=False), encoding='utf-8')
        (sd / 'zhihui_preview.json').write_text(json.dumps(preview, ensure_ascii=False), encoding='utf-8')
        if cfg is not None:
            (sd / 'zhihui_preview_req.json').write_text(json.dumps(cfg, ensure_ascii=False), encoding='utf-8')
    z = build(init, preview)
    print(json.dumps({'asof': z['asof'], 'to': z['to'], **summarize(z)}, ensure_ascii=False))
    if a.dry_run:
        return
    path = Path(a.index)
    text = path.read_text(encoding='utf-8')
    m = PAT.search(text)
    db = json.loads(m.group(2))
    vf = db['videoFlow']
    vf['zhihuiOps'] = z
    have = {d['date'] for d in vf['days']}
    added = []
    for d in daterange(DISPLAY_FROM, z['to']):
        if d not in have:
            vf['days'].append({'date': d, 'posts': None, 'plays': None, 'likes': None, 'comments': None, 'shares': None})
            added.append(d)
    vf['days'].sort(key=lambda r: r['date'])
    block = json.dumps(db, ensure_ascii=False, separators=(',', ':'))
    new = text[:m.start(2)] + block + text[m.end(2):]
    path.write_text(new, encoding='utf-8')
    print('已写入', path, '；videoFlow.days 新增日期:', added or '无')


if __name__ == '__main__':
    main()
