import unittest
from unittest.mock import patch

import library_agent as core
import runtime_v3 as runtime


class DialogueRegressions(unittest.TestCase):
    def test_study_plan_and_edit(self):
        plan = runtime._local_plan('给我制定7天计算机学习计划，每天30分钟', {}, owner='reader')
        self.assertEqual(plan[0], ('build_study_plan', {
            'topic': '计算机', 'days': 7, 'minutes_per_day': 30}))
        edited = runtime._local_plan('改为每天20分钟', {
            'tool': 'build_study_plan', 'args': plan[0][1]}, owner='reader')
        self.assertEqual(edited[0][1]['minutes_per_day'], 20)

    def test_seat_scope_and_rooms(self):
        rows = [
            {'floor': floor, 'room': room, 'area': f'{area}区', 'total_seats': 4,
             'available_seats': 3, 'selectable_seats': 2, 'reserved_seats': 1,
             'seated': 1, 'open': True}
            for floor, room in (('一楼', '101'), ('二楼', '201'), ('三楼', '301'))
            for area in 'ABCD']
        seat_token = core.current_seats.set(rows)
        floor_token = core.active_floor.set(2)
        try:
            plan = runtime._local_plan('查一下全馆空位', {}, owner='reader')
            global_result = runtime._execute(*plan[0], owner='reader')
            self.assertEqual({row['floor'] for row in global_result['data']}, {'一楼', '二楼', '三楼'})
            self.assertEqual(len(global_result['data']), 12)
            for room, floor in (('101', '一楼'), ('201', '二楼'), ('301', '三楼')):
                name, args = runtime._local_plan(f'查一下{room}室还有多少空位', {}, owner='reader')[0]
                result = runtime._execute(name, args, owner='reader')
                self.assertEqual({row['floor'] for row in result['data']}, {floor})
        finally:
            core.active_floor.reset(floor_token)
            core.current_seats.reset(seat_token)

    def test_recommendation_reasons_and_executable_suggestions(self):
        result = runtime._execute('query_books', {'tag': '历史', 'recommend': True})
        self.assertTrue(result['data'])
        self.assertTrue(all(book.get('reason') for book in result['data']))
        prompts = runtime.suggestions('推荐历史书', '', [
            {'type': 'tool', 'tool': 'query_books', 'arguments': {'tag': '历史'}, 'result': result}])
        self.assertIn(f"有《{result['data'][0]['title']}》吗", prompts)
        self.assertIn('给我制定7天历史阅读计划，每天30分钟', prompts)
        self.assertIn('查询我的借阅记录', runtime.suggestions('借书', '', [
            {'type': 'tool', 'tool': 'borrow_book', 'result': {}}]))
        self.assertTrue(all(not text.startswith(('要不要', '需要我'))
                            for text in runtime.suggestions('未知', '', [])))

    def test_study_plan_uses_real_newlines(self):
        reply = core.local_format_reply('build_study_plan', {
            'success': True, 'topic': '计算机', 'days': 1, 'minutes_per_day': 30,
            'data': [{'day': 1, 'title': '算法', 'task': '阅读并总结'}]}, {})
        self.assertIn('\n', reply)
        self.assertNotIn('\\n', reply)


if __name__ == '__main__':
    unittest.main()
