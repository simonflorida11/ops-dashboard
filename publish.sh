#!/usr/bin/env bash
# 校验 index.html 只有 source-data 数据块变了，然后提交并推送到 GitHub Pages。
set -euo pipefail
cd "$(dirname "$0")"
python3 - <<'PY'
import re,json,subprocess,sys
pat=re.compile(r'(<script id="source-data" type="application/json">)(.*?)(</script>)',re.S)
new=open('index.html',encoding='utf-8').read()
old=subprocess.run(['git','show','HEAD:index.html'],capture_output=True,text=True,check=True).stdout
mn,mo=pat.search(new),pat.search(old)
if not mn: sys.exit('index.html 里找不到 source-data 数据块')
json.loads(mn.group(2))
if pat.sub('',new,1)!=pat.sub('',old,1): sys.exit('数据块以外的内容被改动了，拒绝发布')
print('校验通过：只改了数据块')
PY
git add index.html
git diff --cached --quiet && { echo '没有变化，不发布'; exit 0; }
git commit -qm "数据更新 $(date +%F)"
git push -q origin main
echo "已发布：https://simonflorida11.github.io/ops-dashboard/"
