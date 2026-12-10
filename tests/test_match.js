'use strict';
/* Matching logic shared by both query modes. Run with: node tests/test_match.js */
const assert = require('assert');
const M = require('../app/match.js');

// Course codes are normalised to the bare code.
assert.strictEqual(M.normalizeCode(' 202620271-GG61115.026 '), 'GG61115');
assert.strictEqual(M.normalizeCode('gg61115'), 'GG61115');
assert.strictEqual(M.normalizeCode(''), '');
assert.strictEqual(M.normalizeCode(null), '');

// What the student pastes (get-data): one entry per teaching class.
const lessons = { lessons: [
  { code: '202620271-GG61015.001', course: { code: 'GG61015', nameZh: '课程甲' },
    semester: { nameZh: '2026-2027-1' }, scheduleStartWeek: 1 },
  { code: '202620271-GG61015.002', course: { code: 'GG61015', nameZh: '课程甲' },
    semester: { nameZh: '2026-2027-1' }, scheduleStartWeek: 1 },
  { code: '202620271-ZH35204.016', course: { code: 'ZH35204', nameZh: '课程乙' },
    semester: { nameZh: '2026-2027-1' }, scheduleStartWeek: 9 },
  { code: '202620271-GG18002.001', nameZh: '一串教学班名称，不能被当成课程名',
    course: { code: 'GG18002', nameZh: '没有排课周的课程' },
    semester: { nameZh: '2026-2027-1' }, scheduleStartWeek: null },
  { code: '202620271-GG64042.001', course: { code: '', nameZh: '课程丙' },
    semester: { nameZh: '2026-2027-1' }, scheduleStartWeek: 1 },
]};
const fromLessons = M.coursesFromLessons(lessons);
assert.strictEqual(fromLessons.semester, '2026-2027-1');
assert.deepStrictEqual(fromLessons.courses, [
  { code: 'GG61015', name: '课程甲' },
  { code: 'ZH35204', name: '课程乙' },
  { code: 'GG64042', name: '课程丙' },
]);
assert.deepStrictEqual(M.coursesFromLessons(null), { semester: '', courses: [] });
assert.deepStrictEqual(M.coursesFromLessons({ lessons: 'not a list' }), { semester: '', courses: [] });

// What the service reads for an account login (print-data): one entry per time slot.
const table = { studentTableVms: [{ activities: [
  { courseCode: 'GG61015', courseName: '课程甲', weekIndexes: [1, 2] },
  { courseCode: 'GG61015', courseName: '课程甲', weekIndexes: [3] },
  { lessonCode: '202620271-ZH35204.016', courseName: '课程乙', weekIndexes: [1] },
  { courseCode: 'GG18002', courseName: '没有排课周的课程', weekIndexes: [] },
  { courseCode: 'GG64042', courseName: '课程丙', weekIndexes: [1] },
] }] };

// Both modes must lead to exactly the same course list.
assert.deepStrictEqual(M.coursesFromActivities(table), fromLessons.courses);

const schedule = { schema_version: 1, semester: '2026-2027-1',
  generated_at: '2026-12-10T03:36:14+08:00', complete: false, courses: [
    { code: 'GG61015', base_code: 'GG61015', name: 'x', date: '2027-01-12', start: '11:00', end: '12:00' },
    { code: 'GG61015', base_code: 'GG61015', name: 'x', date: '2027-01-12', start: '08:00', end: '09:40' },
    { code: 'GG61015-2', base_code: 'gg61015', name: 'x', date: '2027-01-12', start: '08:00', end: '09:40' },
    { code: 'ZH35204', base_code: 'ZH35204', name: 'y', date: '2027-01-10', start: '10:20', end: '' },
  ] };

const result = M.match(fromLessons.courses, '2026-2027-1', schedule);
assert.strictEqual(result.visible, true);
assert.strictEqual(result.complete, false);
assert.strictEqual(result.generatedAt, '2026-12-10T03:36:14+08:00');
assert.deepStrictEqual(result.items, [
  { name: '课程乙', date: '2027-01-10', starts: ['10:20'], end: '' },
  { name: '课程甲', date: '2027-01-12', starts: ['08:00', '11:00'], end: '09:40' },
]);
assert.deepStrictEqual(result.unmatched, ['课程丙']);

// Output does not depend on the order the courses arrive in (the two modes differ there).
const reversed = M.match(fromLessons.courses.slice().reverse(), '2026-2027-1', schedule);
assert.deepStrictEqual(reversed.items, result.items);
assert.deepStrictEqual(reversed.unmatched, result.unmatched);
const twoUnknown = M.match([{ code: 'ZZ99999', name: '乙课' }, { code: 'AA11111', name: '甲课' }],
  '2026-2027-1', schedule);
assert.deepStrictEqual(twoUnknown.unmatched, ['甲课', '乙课']);

// Only course codes are matched, never names.
const byNameOnly = M.match([{ code: 'ZZ99999', name: '课程甲' }], '2026-2027-1', schedule);
assert.deepStrictEqual(byNameOnly.items, []);
assert.deepStrictEqual(byNameOnly.unmatched, ['课程甲']);

// Guards: another semester, an unknown schema, no schedule at all.
assert.strictEqual(M.match(fromLessons.courses, '2025-2026-2', schedule).reason, 'semester');
assert.strictEqual(M.match(fromLessons.courses, '2025-2026-2', schedule).visible, false);
assert.strictEqual(M.match(fromLessons.courses, '', schedule).visible, true);
assert.strictEqual(M.match(fromLessons.courses, '2026-2027-1', { schema_version: 2 }).reason, 'schedule');
assert.strictEqual(M.match(fromLessons.courses, '2026-2027-1', null).reason, 'schedule');

// Guest search: every published arrangement, filtered by course name or code.
const guestSchedule = { schema_version: 1, semester: '2026-2027-1',
  generated_at: '2026-12-10T03:36:14+08:00', complete: true, courses: [
    { code: 'GG61015', base_code: 'GG61015', name: '高等数学', date: '2027-01-12', start: '11:00', end: '12:00' },
    { code: 'GG61015', base_code: 'GG61015', name: '高等数学', date: '2027-01-12', start: '08:00', end: '09:40' },
    { code: 'ZH35204', base_code: 'ZH35204', name: '中国近现代史纲要', date: '2027-01-10', start: '10:20', end: '12:20' },
    { code: '202620271-GG61015.026', base_code: 'GG61015', name: '高等数学', date: '2027-01-10', start: '10:20', end: '12:20' },
  ] };

const emptyQuery = M.searchSchedule(guestSchedule, '  ');
assert.strictEqual(emptyQuery.visible, true);
assert.strictEqual(emptyQuery.total, 4);
assert.deepStrictEqual(emptyQuery.items, []);

const byName = M.searchSchedule(guestSchedule, '数学');
assert.deepStrictEqual(byName.items, [
  { name: '高等数学', code: 'GG61015', date: '2027-01-10', starts: ['10:20'], end: '12:20' },
  { name: '高等数学', code: 'GG61015', date: '2027-01-12', starts: ['08:00', '11:00'], end: '09:40' },
]);
assert.strictEqual(byName.complete, true);

// Codes are matched case-insensitively and through the embedded course code.
const byCode = M.searchSchedule(guestSchedule, 'gg61015');
assert.strictEqual(byCode.items.length, 2);
assert.strictEqual(M.searchSchedule(guestSchedule, 'ZH35').items.length, 1);
assert.deepStrictEqual(M.searchSchedule(guestSchedule, '不存在').items, []);
assert.strictEqual(M.searchSchedule(guestSchedule, '不存在').total, 4);

assert.strictEqual(M.searchSchedule({ schema_version: 2 }, '数学').reason, 'schedule');
assert.strictEqual(M.searchSchedule(null, '数学').visible, false);
assert.strictEqual(M.searchSchedule(guestSchedule, '数学').generatedAt, '2026-12-10T03:36:14+08:00');

console.log('match.js: all assertions passed');
