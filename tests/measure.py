"""从项目目录运行 .venv/bin/python tests/measure.py。使用临时库实测两题截图。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from statistics import median
from time import perf_counter
import sys
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from fastapi.testclient import TestClient
import app
import storage

image=root/'samples'/'求导错题.png'
data=image.read_bytes()
with TemporaryDirectory() as tmp:
    storage.DB=Path(tmp)/'bench.sqlite3'
    storage.init()
    with TestClient(app.main) as client:
        times=[]
        expected=['复合函数求导','幂函数求导']
        for trial in range(6):
            tic=perf_counter()
            r=client.post('/api/import',data={'sub':'数学'},files={'file':(image.name,data,'image/png')})
            r.raise_for_status()
            x=client.post('/api/preview',json={'sub':'数学','text':r.json()['text']})
            x.raise_for_status()
            samples=x.json()
            times.append((perf_counter()-tic)*1000)
            assert [i['candidates'][0]['name'] for i in samples]==expected
            assert all(i['answer'] for i in samples)
        print('开发自测 · 同一张两题截图，数学科目，FastAPI TestClient，独立临时库，CPU OCR')
        print('含图片识别、拆题、知识点匹配和本地答案匹配。未计浏览器渲染与人工核对。')
        print('首次运行 %.0f ms'%times[0])
        print('预热后 5 次耗时（ms）',*[round(t) for t in times[1:]])
        print('预热后中位数 %.0f ms'%median(times[1:]))
        print('每次均识别为 2 道题，主知识点分别为复合函数求导、幂函数求导，答案非空。')
        print('仅反映当前机器与该样例的处理时间，未测量学习效果或普遍识别准确率。')
