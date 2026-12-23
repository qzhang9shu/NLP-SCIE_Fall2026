import argparse,json
from datetime import datetime
from database import init
from simulation import reset
from agent import run
CASES=[('三楼有空位吗？',{'query_seat_status'}),('四楼有独立插座的空位吗？',{'query_seat_status','query_seat_attributes'}),('几点闭馆？',{'query_library_info'}),('六个人下午两点到四点有讨论室吗？',{'query_seat_status'}),('二楼两个相邻有台灯的空位',{'query_seat_status','query_seat_attributes'})]
if __name__=='__main__':
    init(); t=datetime(2026,12,9,13); reset(t); results=[]
    for q,expected in CASES:
        try:
            answer,logs,ids=run(q,t); actual={x['tool'] for x in logs}; results.append(dict(question=q,tool_selection_ok=expected<=actual,answer=answer,logs=logs,ids=ids))
        except Exception as e: results.append(dict(question=q,error=str(e),tool_selection_ok=False))
    with open('evaluation_results.json','w',encoding='utf-8') as f: json.dump(results,f,ensure_ascii=False,indent=2)
    print('工具选择通过率:',sum(r['tool_selection_ok'] for r in results)/len(results)); print('参数准确性、回答完成率需根据日志人工复核。')
