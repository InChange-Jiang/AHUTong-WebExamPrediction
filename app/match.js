/* Pure helpers shared by both query modes: turn a timetable into course codes, then match
   those codes against the public exam schedule. No DOM here, so the same file runs under Node
   for the tests (tests/test_match.js). */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.ExamMatch = api;
}(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  function normalizeCode(value) {
    var code = String(value == null ? '' : value).trim().toUpperCase();
    var found = /[A-Z]{2}\d{5}(?:-\d+)?/.exec(code);
    return found ? found[0] : code;
  }

  function push(courses, seen, code, name) {
    var key = normalizeCode(code);
    if (key && !seen[key]) {
      seen[key] = true;
      courses.push({ code: key, name: String(name == null ? '' : name).trim() });
    }
  }

  /* print-data: one entry per time slot; slots without teaching weeks are dropped, as in the app. */
  function coursesFromActivities(table) {
    var courses = [];
    var seen = {};
    var students = table && Array.isArray(table.studentTableVms) ? table.studentTableVms : [];
    var activities = (students[0] || {}).activities || [];
    activities.forEach(function (activity) {
      if (!activity || !activity.weekIndexes || !activity.weekIndexes.length) return;
      push(courses, seen, String(activity.courseCode || '').trim() || String(activity.lessonCode || '').trim(),
        activity.courseName);
    });
    return courses;
  }

  /* get-data (what the student copies from the browser): one entry per teaching class. */
  function coursesFromLessons(payload) {
    var courses = [];
    var seen = {};
    var lessons = payload && Array.isArray(payload.lessons) ? payload.lessons : [];
    var semester = '';
    lessons.forEach(function (lesson) {
      if (!lesson) return;
      if (!semester && lesson.semester && lesson.semester.nameZh) semester = String(lesson.semester.nameZh);
      if (lesson.scheduleStartWeek == null) return;
      var course = lesson.course || {};
      push(courses, seen, String(course.code || '').trim() || String(lesson.code || '').trim(), course.nameZh);
    });
    return { semester: semester, courses: courses };
  }

  function match(courses, semester, schedule) {
    var result = { visible: false, reason: '', semester: '', generatedAt: '', complete: true,
      items: [], unmatched: [] };
    if (!schedule || schedule.schema_version !== 1) {
      result.reason = 'schedule';
      return result;
    }
    if (semester && schedule.semester && semester !== schedule.semester) {
      result.reason = 'semester';
      result.semester = String(schedule.semester);
      return result;
    }
    var index = {};
    (schedule.courses || []).forEach(function (row) {
      [row.code, row.base_code].forEach(function (value) {
        var key = normalizeCode(value);
        if (key) {
          if (!index[key]) index[key] = [];
          index[key].push(row);
        }
      });
    });

    var list = courses || [];
    list.forEach(function (course) {
      var key = normalizeCode(course.code);
      var rows = index[key];
      if (!rows) {
        if (course.name) result.unmatched.push({ code: key, name: course.name });
        return;
      }
      var groups = {};
      rows.forEach(function (row) {
        var date = String(row.date || '');
        if (!groups[date]) groups[date] = { starts: {}, end: '' };
        if (row.start) groups[date].starts[String(row.start)] = true;
        if (row.end) groups[date].end = String(row.end);
      });
      Object.keys(groups).forEach(function (date) {
        result.items.push({ name: course.name, date: date, starts: Object.keys(groups[date].starts).sort(),
          end: groups[date].end });
      });
    });
    result.items.sort(function (a, b) {
      return a.date < b.date ? -1 : a.date > b.date ? 1
        : (a.starts[0] || '') < (b.starts[0] || '') ? -1 : (a.starts[0] || '') > (b.starts[0] || '') ? 1
        : a.name < b.name ? -1 : a.name > b.name ? 1 : 0;
    });
    // The two query modes hand the courses over in different orders; sorting keeps their
    // output identical.
    result.unmatched.sort(function (a, b) { return a.code < b.code ? -1 : a.code > b.code ? 1 : 0; });
    result.unmatched = result.unmatched.map(function (course) { return course.name; });
    result.visible = true;
    result.semester = String(schedule.semester || '');
    result.generatedAt = String(schedule.generated_at || '');
    result.complete = schedule.complete !== false;
    return result;
  }

  /* Guest mode: search every published arrangement by course name or code, no timetable involved. */
  function searchSchedule(schedule, query) {
    var result = { visible: false, reason: '', generatedAt: '', complete: true, total: 0, items: [] };
    if (!schedule || schedule.schema_version !== 1) {
      result.reason = 'schedule';
      return result;
    }
    var rows = Array.isArray(schedule.courses) ? schedule.courses : [];
    result.visible = true;
    result.total = rows.length;
    result.generatedAt = String(schedule.generated_at || '');
    result.complete = schedule.complete !== false;
    var needle = String(query == null ? '' : query).trim().toLowerCase();
    if (!needle) return result;

    var groups = {};
    var order = [];
    rows.forEach(function (row) {
      if (!row) return;
      var name = String(row.name || '').trim();
      var code = normalizeCode(row.code || row.base_code || '');
      var haystacks = [name, String(row.code || ''), String(row.base_code || ''), code];
      var hit = haystacks.some(function (value) {
        return value && value.toLowerCase().indexOf(needle) >= 0;
      });
      if (!hit) return;
      var date = String(row.date || '');
      var key = name + '\n' + date;
      var group = groups[key];
      if (!group) {
        group = groups[key] = { name: name || code || '未命名课程', code: code, date: date, starts: [], end: '' };
        order.push(group);
      }
      var start = String(row.start || '');
      if (start && group.starts.indexOf(start) < 0) group.starts.push(start);
      if (row.end) group.end = String(row.end);
    });
    order.forEach(function (group) { group.starts.sort(); });
    order.sort(function (a, b) {
      return a.date < b.date ? -1 : a.date > b.date ? 1
        : (a.starts[0] || '') < (b.starts[0] || '') ? -1 : (a.starts[0] || '') > (b.starts[0] || '') ? 1
        : a.name < b.name ? -1 : a.name > b.name ? 1 : 0;
    });
    result.items = order;
    return result;
  }

  return { normalizeCode: normalizeCode, coursesFromActivities: coursesFromActivities,
    coursesFromLessons: coursesFromLessons, match: match, searchSchedule: searchSchedule };
}));
