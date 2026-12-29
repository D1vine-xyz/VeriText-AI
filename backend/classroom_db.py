"""
Module CSDL Nghiệp vụ Lớp học & Kho Nộp Bài Trực Tuyến (VeriText AI Classroom Drive)
Hỗ trợ vòng khép kín Sinh viên <-> Giảng viên trên Microsoft SQL Server 2022:
- Giảng viên tạo lớp (kèm mã tham gia lớp duy nhất) và mở các Thư mục Đợt nộp bài.
- Sinh viên nhập mã tham gia lớp, nộp tệp bài làm đa phiên bản (v1, v2...), tự áp ngưỡng & Từ điển của Giảng viên.
- Giảng viên xem bảng bài nộp, quét trùng lặp chéo nội bộ, đối chiếu v1 -> v2, tải tệp gốc, phê duyệt & ghi lời phê đồng bộ sang PDF QR.
"""

import json
import os
import re
import secrets
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import database as db
import storage_manager as sm
import text_forensics as tfx

_JOIN_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
VALID_SUBMISSION_STATUSES = {"submitted", "approved", "revise", "interview"}
VALID_ASSIGNMENT_STATUSES = {"open", "closed"}


def _fmt_dt(val: Any) -> str:
    if not val:
        return ""
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d %H:%M:%S")
    return str(val)


def _parse_due_at(raw_due: Optional[str]) -> Optional[datetime]:
    if not raw_due:
        return None
    txt = str(raw_due).strip()
    if not txt:
        return None
    # Hỗ trợ chuẩn ISO-8601 có múi giờ (Z hoặc +07:00) -> quy đổi sang giờ địa phương máy chủ
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", txt):
        dt_date = datetime.strptime(txt, "%Y-%m-%d")
        return dt_date.replace(hour=23, minute=59, second=0)
    try:
        iso_candidate = txt[:-1] + "+00:00" if txt.endswith(("Z", "z")) else txt
        dt_iso = datetime.fromisoformat(iso_candidate)
        if dt_iso.tzinfo is not None:
            dt_iso = dt_iso.astimezone().replace(tzinfo=None)
        return dt_iso.replace(microsecond=0)
    except ValueError:
        pass
    for fmt in (
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
    ):
        try:
            return datetime.strptime(txt[:19], fmt)
        except ValueError:
            continue
    raise ValueError("Định dạng hạn nộp không hợp lệ (hỗ trợ YYYY-MM-DD hoặc YYYY-MM-DDTHH:MM).")


def _generate_unique_join_code(cursor, preferred: Optional[str] = None) -> str:
    if preferred:
        clean = "".join(ch for ch in str(preferred).upper() if ch.isalnum() or ch == "-")[:16]
        if len(clean) >= 4:
            cursor.execute("SELECT 1 FROM courses WHERE join_code = ?;", (clean,))
            if not cursor.fetchone():
                return clean
    for _ in range(30):
        code = "VT-" + "".join(secrets.choice(_JOIN_ALPHABET) for _ in range(5))
        cursor.execute("SELECT 1 FROM courses WHERE join_code = ?;", (code,))
        if not cursor.fetchone():
            return code
    return "VT-" + secrets.token_hex(3).upper()


def _parse_json_list(raw_val: Any) -> List[Dict[str, Any]]:
    if not raw_val:
        return []
    if isinstance(raw_val, list):
        return raw_val
    try:
        parsed = json.loads(str(raw_val))
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


# ==============================================================================
# 1. QUẢN LÝ LỚP HỌC (COURSES & ENROLLMENTS)
# ==============================================================================

def create_course(
    teacher_id: int,
    course_code: str,
    course_name: str,
    semester: str = "HK1 2026-2027",
    description: str = "",
    preferred_join_code: Optional[str] = None,
) -> Dict[str, Any]:
    clean_code = str(course_code or "").strip()[:60]
    clean_name = str(course_name or "").strip()[:255]
    clean_sem = str(semester or "HK1 2026-2027").strip()[:60]
    clean_desc = str(description or "").strip()[:2000]
    if not clean_code or not clean_name:
        raise ValueError("Vui lòng nhập đầy đủ Mã lớp và Tên lớp học phần.")

    with db.get_connection() as conn:
        cursor = conn.cursor()
        join_code = _generate_unique_join_code(cursor, preferred=preferred_join_code)
        cursor.execute(
            """
            INSERT INTO courses (teacher_id, course_code, course_name, semester, join_code, description)
            OUTPUT INSERTED.id, INSERTED.created_at
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (int(teacher_id), clean_code, clean_name, clean_sem, join_code, clean_desc or None),
        )
        row = cursor.fetchone()
        course_id = int(row[0])
        created_at = _fmt_dt(row[1])
        conn.commit()

    teacher = db.get_user_by_id(int(teacher_id)) or {}
    return {
        "id": course_id,
        "teacher_id": int(teacher_id),
        "teacher_name": teacher.get("full_name", "Giảng viên"),
        "teacher_email": teacher.get("email", ""),
        "course_code": clean_code,
        "course_name": clean_name,
        "semester": clean_sem,
        "join_code": join_code,
        "description": clean_desc,
        "is_archived": False,
        "student_count": 0,
        "assignment_count": 0,
        "submission_count": 0,
        "created_at": created_at,
    }


def list_courses_for_user(user_id: int, role: str) -> List[Dict[str, Any]]:
    """Liệt kê lớp học theo đúng vai trò: Giảng viên xem lớp mình tạo, Sinh viên xem lớp đã tham gia."""
    is_teacher = role in ("teacher", "admin")
    with db.get_connection() as conn:
        cursor = conn.cursor()
        if role == "admin":
            cursor.execute(
                """
                SELECT c.id, c.teacher_id, u.full_name, u.email, c.course_code, c.course_name,
                       c.semester, c.join_code, c.description, c.is_archived, c.created_at,
                       (SELECT COUNT(*) FROM course_enrollments ce WHERE ce.course_id = c.id) AS student_count,
                       (SELECT COUNT(*) FROM assignments a WHERE a.course_id = c.id) AS assignment_count,
                       (SELECT COUNT(*) FROM assignment_submissions s
                        INNER JOIN assignments a2 ON s.assignment_id = a2.id
                        WHERE a2.course_id = c.id AND s.is_latest = 1) AS submission_count
                FROM courses c
                LEFT JOIN users u ON c.teacher_id = u.id
                WHERE c.is_archived = 0
                ORDER BY c.id DESC;
                """
            )
        elif is_teacher:
            cursor.execute(
                """
                SELECT c.id, c.teacher_id, u.full_name, u.email, c.course_code, c.course_name,
                       c.semester, c.join_code, c.description, c.is_archived, c.created_at,
                       (SELECT COUNT(*) FROM course_enrollments ce WHERE ce.course_id = c.id) AS student_count,
                       (SELECT COUNT(*) FROM assignments a WHERE a.course_id = c.id) AS assignment_count,
                       (SELECT COUNT(*) FROM assignment_submissions s
                        INNER JOIN assignments a2 ON s.assignment_id = a2.id
                        WHERE a2.course_id = c.id AND s.is_latest = 1) AS submission_count
                FROM courses c
                LEFT JOIN users u ON c.teacher_id = u.id
                WHERE c.teacher_id = ? AND c.is_archived = 0
                ORDER BY c.id DESC;
                """,
                (int(user_id),),
            )
        else:
            cursor.execute(
                """
                SELECT c.id, c.teacher_id, u.full_name, u.email, c.course_code, c.course_name,
                       c.semester, c.join_code, c.description, c.is_archived, c.created_at,
                       (SELECT COUNT(*) FROM course_enrollments ce2 WHERE ce2.course_id = c.id) AS student_count,
                       (SELECT COUNT(*) FROM assignments a WHERE a.course_id = c.id) AS assignment_count,
                       (SELECT COUNT(*) FROM assignment_submissions s
                        INNER JOIN assignments a2 ON s.assignment_id = a2.id
                        WHERE a2.course_id = c.id AND s.student_id = ? AND s.is_latest = 1) AS my_submitted_count
                FROM courses c
                INNER JOIN course_enrollments ce ON ce.course_id = c.id
                LEFT JOIN users u ON c.teacher_id = u.id
                WHERE ce.student_id = ? AND c.is_archived = 0
                ORDER BY ce.enrolled_at DESC, c.id DESC;
                """,
                (int(user_id), int(user_id)),
            )

        rows = cursor.fetchall()
        results: List[Dict[str, Any]] = []
        for r in rows:
            results.append({
                "id": int(r[0]),
                "teacher_id": int(r[1]),
                "teacher_name": r[2] or "Giảng viên",
                "teacher_email": r[3] or "",
                "course_code": r[4] or "",
                "course_name": r[5] or "",
                "semester": r[6] or "",
                "join_code": r[7] or "",
                "description": r[8] or "",
                "is_archived": bool(r[9]),
                "created_at": _fmt_dt(r[10]),
                "student_count": int(r[11] or 0),
                "assignment_count": int(r[12] or 0),
                "submission_count": int(r[13] or 0),
            })
        return results


def join_course_by_code(student_id: int, join_code: str) -> Tuple[Optional[Dict[str, Any]], bool]:
    """Sinh viên nhập mã tham gia lớp (không phân biệt hoa thường). Trả về (course_dict, already_enrolled)."""
    clean = str(join_code or "").strip().upper()
    if not clean:
        raise ValueError("Vui lòng nhập mã tham gia lớp học.")

    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT c.id, c.teacher_id, u.full_name, u.email, c.course_code, c.course_name,
                   c.semester, c.join_code, c.description, c.created_at
            FROM courses c
            LEFT JOIN users u ON c.teacher_id = u.id
            WHERE UPPER(c.join_code) = ? AND c.is_archived = 0;
            """,
            (clean,),
        )
        row = cursor.fetchone()
        if not row:
            return None, False

        course_id = int(row[0])
        cursor.execute(
            "SELECT id FROM course_enrollments WHERE course_id = ? AND student_id = ?;",
            (course_id, int(student_id)),
        )
        already = cursor.fetchone() is not None
        if not already:
            try:
                cursor.execute(
                    "INSERT INTO course_enrollments (course_id, student_id) VALUES (?, ?);",
                    (course_id, int(student_id)),
                )
                conn.commit()
            except db.pyodbc.IntegrityError:
                conn.rollback()
                already = True

        return (
            {
                "id": course_id,
                "teacher_id": int(row[1]),
                "teacher_name": row[2] or "Giảng viên",
                "teacher_email": row[3] or "",
                "course_code": row[4] or "",
                "course_name": row[5] or "",
                "semester": row[6] or "",
                "join_code": row[7] or "",
                "description": row[8] or "",
                "created_at": _fmt_dt(row[9]),
            },
            already,
        )


def is_user_in_course(course_id: int, user_id: int, role: str) -> bool:
    if role == "admin":
        return True
    with db.get_connection() as conn:
        cursor = conn.cursor()
        if role == "teacher":
            cursor.execute("SELECT 1 FROM courses WHERE id = ? AND teacher_id = ?;", (int(course_id), int(user_id)))
            return cursor.fetchone() is not None
        cursor.execute(
            "SELECT 1 FROM course_enrollments WHERE course_id = ? AND student_id = ?;",
            (int(course_id), int(user_id)),
        )
        return cursor.fetchone() is not None


def get_course_detail(course_id: int, user_id: int, role: str) -> Optional[Dict[str, Any]]:
    if not is_user_in_course(course_id, user_id, role):
        return None

    is_teacher = role in ("teacher", "admin")
    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT c.id, c.teacher_id, u.full_name, u.email, c.course_code, c.course_name,
                   c.semester, c.join_code, c.description, c.is_archived, c.created_at
            FROM courses c
            LEFT JOIN users u ON c.teacher_id = u.id
            WHERE c.id = ?;
            """,
            (int(course_id),),
        )
        c = cursor.fetchone()
        if not c:
            return None

        # Danh sách sinh viên đã ghi danh
        cursor.execute(
            """
            SELECT u.id, u.full_name, u.email, u.academic_code, u.class_name, ce.enrolled_at
            FROM course_enrollments ce
            INNER JOIN users u ON ce.student_id = u.id
            WHERE ce.course_id = ?
            ORDER BY u.full_name ASC;
            """,
            (int(course_id),),
        )
        students = [
            {
                "id": int(s[0]),
                "full_name": s[1] or "",
                "email": s[2] or "",
                "academic_code": s[3] or "",
                "class_name": s[4] or "",
                "enrolled_at": _fmt_dt(s[5]),
            }
            for s in cursor.fetchall()
        ]

        # Danh sách đợt bài tập của lớp
        cursor.execute(
            """
            SELECT a.id, a.title, a.instructions, a.due_at, a.threshold, a.strictness_preset,
                   a.filter_quotes, a.filter_references, a.allow_student_see_ai, a.allow_resubmit,
                   a.status, a.created_at, a.similarity_report
            FROM assignments a
            WHERE a.course_id = ?
            ORDER BY a.id DESC;
            """,
            (int(course_id),),
        )
        a_rows = cursor.fetchall()
        assignments: List[Dict[str, Any]] = []
        for a in a_rows:
            aid = int(a[0])
            allow_see_ai = bool(a[8])
            sim_pairs = _parse_json_list(a[12])
            a_item: Dict[str, Any] = {
                "id": aid,
                "course_id": int(course_id),
                "title": a[1] or "",
                "instructions": a[2] or "",
                "due_at": _fmt_dt(a[3]),
                "threshold": float(a[4] or 0.5),
                "strictness_preset": tfx.normalize_preset(a[5], default="balanced"),
                "preset_label": tfx.get_preset_label(a[5]),
                "filter_quotes": bool(a[6]),
                "filter_references": bool(a[7]),
                "allow_student_see_ai": allow_see_ai,
                "allow_resubmit": bool(a[9]),
                "status": a[10] or "open",
                "created_at": _fmt_dt(a[11]),
                "similarity_pair_count": len(sim_pairs),
            }

            if is_teacher:
                cursor.execute(
                    """
                    SELECT COUNT(*) AS total_sub,
                           SUM(CASE WHEN dh.risk_level = 'high' THEN 1 ELSE 0 END) AS high_cnt,
                           SUM(CASE WHEN s.submission_status IN ('approved', 'revise', 'interview') THEN 1 ELSE 0 END) AS reviewed_cnt
                    FROM assignment_submissions s
                    LEFT JOIN detection_history dh ON s.scan_id = dh.id
                    WHERE s.assignment_id = ? AND s.is_latest = 1;
                    """,
                    (aid,),
                )
                stat = cursor.fetchone()
                a_item["submitted_count"] = int(stat[0] or 0)
                a_item["high_risk_count"] = int(stat[1] or 0)
                a_item["reviewed_count"] = int(stat[2] or 0)
                a_item["enrolled_count"] = len(students)
            else:
                cursor.execute(
                    """
                    SELECT TOP 1 s.id, s.version_number, s.original_filename, s.is_late,
                                 s.submission_status, s.teacher_grade, s.teacher_feedback,
                                 s.submitted_at, s.scan_id, dh.ai_probability, dh.risk_level
                    FROM assignment_submissions s
                    LEFT JOIN detection_history dh ON s.scan_id = dh.id
                    WHERE s.assignment_id = ? AND s.student_id = ? AND s.is_latest = 1
                    ORDER BY s.version_number DESC;
                    """,
                    (aid, int(user_id)),
                )
                ms = cursor.fetchone()
                if ms:
                    a_item["my_submission"] = {
                        "id": int(ms[0]),
                        "version_number": int(ms[1] or 1),
                        "original_filename": ms[2] or "",
                        "is_late": bool(ms[3]),
                        "submission_status": ms[4] or "submitted",
                        "teacher_grade": ms[5] or "",
                        "teacher_feedback": ms[6] or "",
                        "submitted_at": _fmt_dt(ms[7]),
                        "scan_id": int(ms[8]) if (allow_see_ai and ms[8]) else None,
                        "ai_probability": float(ms[9]) if (allow_see_ai and ms[9] is not None) else None,
                        "risk_level": (ms[10] or "") if allow_see_ai else "",
                        "ai_hidden_by_teacher": not allow_see_ai,
                    }
                else:
                    a_item["my_submission"] = None

            assignments.append(a_item)

        return {
            "id": int(c[0]),
            "teacher_id": int(c[1]),
            "teacher_name": c[2] or "Giảng viên",
            "teacher_email": c[3] or "",
            "course_code": c[4] or "",
            "course_name": c[5] or "",
            "semester": c[6] or "",
            "join_code": c[7] or "",
            "description": c[8] or "",
            "is_archived": bool(c[9]),
            "created_at": _fmt_dt(c[10]),
            "student_count": len(students),
            "students": students if is_teacher else [],
            "assignments": assignments,
        }


def delete_course(course_id: int, teacher_id: int, role: str = "teacher") -> bool:
    with db.get_connection() as conn:
        cursor = conn.cursor()
        if role == "admin":
            cursor.execute("SELECT id FROM courses WHERE id = ?;", (int(course_id),))
        else:
            cursor.execute("SELECT id FROM courses WHERE id = ? AND teacher_id = ?;", (int(course_id), int(teacher_id)))
        if not cursor.fetchone():
            return False
        # Xóa trước các bản ghi detection_history thuộc đợt ẩn điểm AI để tránh rò rỉ ngược vào /history sau khi xóa lớp
        cursor.execute(
            """
            DELETE FROM detection_history
            WHERE id IN (
                SELECT s.scan_id
                FROM assignment_submissions s
                INNER JOIN assignments a ON s.assignment_id = a.id
                WHERE a.course_id = ? AND a.allow_student_see_ai = 0 AND s.scan_id IS NOT NULL
            );
            """,
            (int(course_id),),
        )
        cursor.execute("DELETE FROM courses WHERE id = ?;", (int(course_id),))
        conn.commit()
    sm.delete_course_folder(int(course_id))
    return True


# ==============================================================================
# 2. QUẢN LÝ ĐỢT BÀI TẬP (ASSIGNMENTS)
# ==============================================================================

def create_assignment(
    course_id: int,
    teacher_id: int,
    title: str,
    instructions: str = "",
    due_at: Optional[str] = None,
    threshold: Optional[float] = None,
    strictness_preset: str = "balanced",
    filter_quotes: bool = False,
    filter_references: bool = True,
    allow_student_see_ai: bool = True,
    allow_resubmit: bool = True,
    role: str = "teacher",
) -> Optional[Dict[str, Any]]:
    clean_title = str(title or "").strip()[:255]
    if not clean_title:
        raise ValueError("Vui lòng nhập tên đợt bài tập.")
    clean_inst = str(instructions or "").strip()[:4000]
    due_dt = _parse_due_at(due_at)
    preset = tfx.normalize_preset(strictness_preset, default="balanced")
    raw_threshold = tfx.get_preset_threshold(preset, 0.50) if threshold is None else float(threshold)
    eff_threshold = max(0.05, min(0.95, raw_threshold))

    with db.get_connection() as conn:
        cursor = conn.cursor()
        if role == "admin":
            cursor.execute("SELECT id, teacher_id FROM courses WHERE id = ?;", (int(course_id),))
        else:
            cursor.execute("SELECT id, teacher_id FROM courses WHERE id = ? AND teacher_id = ?;", (int(course_id), int(teacher_id)))
        course_row = cursor.fetchone()
        if not course_row:
            return None
        owner_teacher_id = int(course_row[1])

        cursor.execute(
            """
            INSERT INTO assignments (
                course_id, teacher_id, title, instructions, due_at,
                threshold, strictness_preset, filter_quotes, filter_references,
                allow_student_see_ai, allow_resubmit, status
            )
            OUTPUT INSERTED.id, INSERTED.created_at
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open');
            """,
            (
                int(course_id),
                owner_teacher_id,
                clean_title,
                clean_inst or None,
                due_dt,
                eff_threshold,
                preset,
                1 if filter_quotes else 0,
                1 if filter_references else 0,
                1 if allow_student_see_ai else 0,
                1 if allow_resubmit else 0,
            ),
        )
        row = cursor.fetchone()
        aid = int(row[0])
        created_at = _fmt_dt(row[1])
        conn.commit()

    return {
        "id": aid,
        "course_id": int(course_id),
        "teacher_id": owner_teacher_id,
        "title": clean_title,
        "instructions": clean_inst,
        "due_at": _fmt_dt(due_dt),
        "threshold": eff_threshold,
        "strictness_preset": preset,
        "preset_label": tfx.get_preset_label(preset),
        "filter_quotes": bool(filter_quotes),
        "filter_references": bool(filter_references),
        "allow_student_see_ai": bool(allow_student_see_ai),
        "allow_resubmit": bool(allow_resubmit),
        "status": "open",
        "created_at": created_at,
    }


def update_assignment(assignment_id: int, teacher_id: int, patch: Dict[str, Any], role: str = "teacher") -> Optional[Dict[str, Any]]:
    with db.get_connection() as conn:
        cursor = conn.cursor()
        if role == "admin":
            cursor.execute("SELECT id, course_id FROM assignments WHERE id = ?;", (int(assignment_id),))
        else:
            cursor.execute("SELECT id, course_id FROM assignments WHERE id = ? AND teacher_id = ?;", (int(assignment_id), int(teacher_id)))
        if not cursor.fetchone():
            return None

        sets: List[str] = []
        params: List[Any] = []
        if "title" in patch and patch["title"] is not None:
            t = str(patch["title"]).strip()[:255]
            if not t:
                raise ValueError("Tên đợt bài tập không được để trống.")
            sets.append("title = ?")
            params.append(t)
        if "instructions" in patch and patch["instructions"] is not None:
            sets.append("instructions = ?")
            params.append(str(patch["instructions"]).strip()[:4000] or None)
        if "due_at" in patch:
            due_dt = _parse_due_at(patch["due_at"])
            sets.append("due_at = ?")
            params.append(due_dt)
        if "status" in patch and patch["status"] is not None:
            st = str(patch["status"]).strip().lower()
            if st not in VALID_ASSIGNMENT_STATUSES:
                raise ValueError("Trạng thái đợt bài chỉ chấp nhận 'open' hoặc 'closed'.")
            sets.append("status = ?")
            params.append(st)
        if "allow_student_see_ai" in patch and patch["allow_student_see_ai"] is not None:
            sets.append("allow_student_see_ai = ?")
            params.append(1 if patch["allow_student_see_ai"] else 0)
        if "allow_resubmit" in patch and patch["allow_resubmit"] is not None:
            sets.append("allow_resubmit = ?")
            params.append(1 if patch["allow_resubmit"] else 0)
        if "strictness_preset" in patch and patch["strictness_preset"] is not None:
            p_clean = tfx.normalize_preset(patch["strictness_preset"], default="balanced")
            sets.append("strictness_preset = ?")
            params.append(p_clean)
            if "threshold" not in patch or patch["threshold"] is None:
                sets.append("threshold = ?")
                params.append(tfx.get_preset_threshold(p_clean, 0.50))
        if "threshold" in patch and patch["threshold"] is not None:
            t_clean = max(0.05, min(0.95, float(patch["threshold"])))
            sets.append("threshold = ?")
            params.append(t_clean)
        if "filter_quotes" in patch and patch["filter_quotes"] is not None:
            sets.append("filter_quotes = ?")
            params.append(1 if patch["filter_quotes"] else 0)
        if "filter_references" in patch and patch["filter_references"] is not None:
            sets.append("filter_references = ?")
            params.append(1 if patch["filter_references"] else 0)

        if sets:
            params.append(int(assignment_id))
            cursor.execute(f"UPDATE assignments SET {', '.join(sets)} WHERE id = ?;", tuple(params))
            conn.commit()

    return get_assignment_detail(int(assignment_id), int(teacher_id), role)


def delete_assignment(assignment_id: int, teacher_id: int, role: str = "teacher") -> bool:
    course_id = None
    with db.get_connection() as conn:
        cursor = conn.cursor()
        if role == "admin":
            cursor.execute("SELECT course_id FROM assignments WHERE id = ?;", (int(assignment_id),))
        else:
            cursor.execute(
                "SELECT course_id FROM assignments WHERE id = ? AND teacher_id = ?;",
                (int(assignment_id), int(teacher_id)),
            )
        row = cursor.fetchone()
        if not row:
            return False
        course_id = int(row[0])
        # Bảo vệ quyền ẩn điểm AI: xóa các lượt scan ẩn trước khi cascade xóa assignment_submissions
        cursor.execute(
            """
            DELETE FROM detection_history
            WHERE id IN (
                SELECT s.scan_id
                FROM assignment_submissions s
                INNER JOIN assignments a ON s.assignment_id = a.id
                WHERE a.id = ? AND a.allow_student_see_ai = 0 AND s.scan_id IS NOT NULL
            );
            """,
            (int(assignment_id),),
        )
        cursor.execute("DELETE FROM assignments WHERE id = ?;", (int(assignment_id),))
        conn.commit()
    sm.delete_assignment_folder(course_id, int(assignment_id))
    return True


def get_assignment_context_for_submit(assignment_id: int) -> Optional[Dict[str, Any]]:
    """Lấy đầy đủ cấu hình chấm bài + Từ điển thuật ngữ chuyên ngành của Giảng viên phụ trách lớp."""
    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT a.id, a.course_id, a.teacher_id, a.title, a.due_at, a.threshold,
                   a.strictness_preset, a.filter_quotes, a.filter_references,
                   a.allow_student_see_ai, a.allow_resubmit, a.status,
                   c.course_code, c.course_name, u.preferences, u.default_preset
            FROM assignments a
            INNER JOIN courses c ON a.course_id = c.id
            LEFT JOIN users u ON a.teacher_id = u.id
            WHERE a.id = ?;
            """,
            (int(assignment_id),),
        )
        r = cursor.fetchone()
        if not r:
            return None
        prefs = db._parse_user_preferences(r[14], r[15] or "balanced")
        return {
            "id": int(r[0]),
            "course_id": int(r[1]),
            "teacher_id": int(r[2]),
            "title": r[3] or "",
            "due_at": r[4],
            "threshold": float(r[5] or 0.5),
            "strictness_preset": r[6] or "balanced",
            "filter_quotes": bool(r[7]),
            "filter_references": bool(r[8]),
            "allow_student_see_ai": bool(r[9]),
            "allow_resubmit": bool(r[10]),
            "status": r[11] or "open",
            "course_code": r[12] or "",
            "course_name": r[13] or "",
            "teacher_domain_whitelist": list(prefs.get("domain_whitelist") or []),
        }


def update_assignment_similarity(assignment_id: int, similarity_pairs: List[Dict[str, Any]]) -> None:
    sim_json = json.dumps(similarity_pairs or [], ensure_ascii=False) if similarity_pairs else None
    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE assignments SET similarity_report = ? WHERE id = ?;",
            (sim_json, int(assignment_id)),
        )
        conn.commit()


def get_latest_submissions_for_similarity(assignment_id: int) -> List[Dict[str, Any]]:
    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT s.id, s.scan_id, s.original_filename, u.full_name, u.academic_code,
                   COALESCE(dh.full_text, dh.text_snippet) AS body_text
            FROM assignment_submissions s
            INNER JOIN users u ON s.student_id = u.id
            LEFT JOIN detection_history dh ON s.scan_id = dh.id
            WHERE s.assignment_id = ? AND s.is_latest = 1;
            """,
            (int(assignment_id),),
        )
        docs = []
        for r in cursor.fetchall():
            txt = str(r[5] or "").strip()
            if not txt:
                continue
            code = (r[4] or "").strip()
            name = (r[3] or "Sinh viên").strip()
            label = f"{code} — {name}" if code else name
            docs.append({
                "submission_id": int(r[0]),
                "scan_id": int(r[1]) if r[1] else None,
                "filename": r[2] or "",
                "student_label": label,
                "text": txt,
            })
        return docs


def get_assignment_detail(assignment_id: int, user_id: int, role: str) -> Optional[Dict[str, Any]]:
    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT a.id, a.course_id, a.teacher_id, a.title, a.instructions, a.due_at,
                   a.threshold, a.strictness_preset, a.filter_quotes, a.filter_references,
                   a.allow_student_see_ai, a.allow_resubmit, a.similarity_report, a.status, a.created_at,
                   c.course_code, c.course_name, c.join_code, u.full_name
            FROM assignments a
            INNER JOIN courses c ON a.course_id = c.id
            LEFT JOIN users u ON a.teacher_id = u.id
            WHERE a.id = ?;
            """,
            (int(assignment_id),),
        )
        a = cursor.fetchone()
        if not a:
            return None

        course_id = int(a[1])
        teacher_id = int(a[2])
        is_teacher = role in ("teacher", "admin")
        if role == "teacher" and teacher_id != int(user_id):
            return None
        if role == "student":
            cursor.execute(
                "SELECT 1 FROM course_enrollments WHERE course_id = ? AND student_id = ?;",
                (course_id, int(user_id)),
            )
            if not cursor.fetchone():
                return None

        allow_see_ai = bool(a[10])
        sim_pairs = _parse_json_list(a[12])
        base = {
            "id": int(a[0]),
            "course_id": course_id,
            "teacher_id": teacher_id,
            "teacher_name": a[18] or "Giảng viên",
            "course_code": a[15] or "",
            "course_name": a[16] or "",
            "join_code": a[17] or "",
            "title": a[3] or "",
            "instructions": a[4] or "",
            "due_at": _fmt_dt(a[5]),
            "threshold": float(a[6] or 0.5),
            "strictness_preset": tfx.normalize_preset(a[7], default="balanced"),
            "preset_label": tfx.get_preset_label(a[7]),
            "filter_quotes": bool(a[8]),
            "filter_references": bool(a[9]),
            "allow_student_see_ai": allow_see_ai,
            "allow_resubmit": bool(a[11]),
            "status": a[13] or "open",
            "created_at": _fmt_dt(a[14]),
        }

        if is_teacher:
            # Danh sách toàn bộ bài nộp mới nhất của từng sinh viên
            cursor.execute(
                """
                SELECT s.id, s.student_id, u.full_name, u.email, u.academic_code, u.class_name,
                       s.scan_id, s.version_number, s.original_filename, s.stored_rel_path,
                       s.file_size_bytes, s.file_sha256, s.is_late, s.submission_status,
                       s.teacher_grade, s.teacher_feedback, s.reviewed_by, s.reviewed_at, s.submitted_at,
                       dh.language, dh.label, dh.ai_probability, dh.human_probability, dh.confidence,
                       dh.word_count, dh.perplexity_score, dh.burstiness_score,
                       dh.has_bypass_warning, dh.authorship_tier, dh.risk_level, dh.inference_time_ms
                FROM assignment_submissions s
                INNER JOIN users u ON s.student_id = u.id
                LEFT JOIN detection_history dh ON s.scan_id = dh.id
                WHERE s.assignment_id = ? AND s.is_latest = 1
                ORDER BY COALESCE(dh.has_bypass_warning, 0) DESC, COALESCE(dh.ai_probability, 0) DESC, s.submitted_at DESC;
                """,
                (int(assignment_id),),
            )
            sub_rows = cursor.fetchall()
            submissions: List[Dict[str, Any]] = []
            submitted_student_ids = set()
            high_cnt = mod_cnt = safe_cnt = bp_cnt = rev_cnt = scored_cnt = 0
            ai_sum = 0.0

            for r in sub_rows:
                sid = int(r[1])
                submitted_student_ids.add(sid)
                has_scan = r[6] is not None and r[21] is not None
                ai_prob = float(r[21]) if has_scan else None
                has_bp = bool(r[27]) if has_scan else False
                if has_scan and ai_prob is not None:
                    r_level = r[29] or ("high" if (ai_prob >= 0.75 or has_bp) else "moderate" if ai_prob >= 0.45 else "safe")
                    if r_level == "high":
                        high_cnt += 1
                    elif r_level == "moderate":
                        mod_cnt += 1
                    else:
                        safe_cnt += 1
                    ai_sum += ai_prob
                    scored_cnt += 1
                else:
                    r_level = "unknown"
                if has_bp:
                    bp_cnt += 1
                st_val = r[13] or "submitted"
                if st_val in ("approved", "revise", "interview"):
                    rev_cnt += 1

                ver_num = int(r[7] or 1)
                submissions.append({
                    "id": int(r[0]),
                    "student_id": sid,
                    "student_name": r[2] or "Sinh viên",
                    "student_email": r[3] or "",
                    "student_code": r[4] or "",
                    "student_class": r[5] or "",
                    "scan_id": int(r[6]) if r[6] else None,
                    "version_number": ver_num,
                    "has_previous_version": ver_num > 1,
                    "original_filename": r[8] or "",
                    "stored_rel_path": r[9] or "",
                    "file_size_bytes": int(r[10] or 0),
                    "file_sha256": r[11] or "",
                    "is_late": bool(r[12]),
                    "submission_status": st_val,
                    "teacher_grade": r[14] or "",
                    "teacher_feedback": r[15] or "",
                    "reviewed_by": r[16] or "",
                    "reviewed_at": _fmt_dt(r[17]),
                    "submitted_at": _fmt_dt(r[18]),
                    "language": r[19] or "vi",
                    "verdict": r[20] or "",
                    "ai_probability": round(ai_prob, 4) if ai_prob is not None else None,
                    "human_probability": round(float(r[22] if r[22] is not None else (1.0 - ai_prob)), 4) if ai_prob is not None else None,
                    "confidence": r[23] or "",
                    "word_count": int(r[24] or 0),
                    "perplexity_score": r[25],
                    "burstiness_score": r[26],
                    "has_bypass_warning": has_bp,
                    "authorship_tier": r[28] or "",
                    "risk_level": r_level,
                    "inference_time_ms": float(r[30] or 0.0),
                })

            # Danh sách sinh viên đã tham gia lớp nhưng chưa nộp bài
            cursor.execute(
                """
                SELECT u.id, u.full_name, u.email, u.academic_code, u.class_name
                FROM course_enrollments ce
                INNER JOIN users u ON ce.student_id = u.id
                WHERE ce.course_id = ?
                ORDER BY u.full_name ASC;
                """,
                (course_id,),
            )
            all_enrolled = cursor.fetchall()
            not_submitted = [
                {
                    "student_id": int(st[0]),
                    "student_name": st[1] or "",
                    "student_email": st[2] or "",
                    "student_code": st[3] or "",
                    "student_class": st[4] or "",
                }
                for st in all_enrolled
                if int(st[0]) not in submitted_student_ids
            ]

            total_sub = len(submissions)
            base.update({
                "enrolled_count": len(all_enrolled),
                "submitted_count": total_sub,
                "not_submitted_count": len(not_submitted),
                "high_risk_count": high_cnt,
                "moderate_risk_count": mod_cnt,
                "safe_count": safe_cnt,
                "bypass_count": bp_cnt,
                "reviewed_count": rev_cnt,
                "avg_ai_probability": round(ai_sum / scored_cnt, 4) if scored_cnt > 0 else 0.0,
                "similarity_pairs": sim_pairs,
                "similarity_pair_count": len(sim_pairs),
                "submissions": submissions,
                "not_submitted_students": not_submitted,
            })
            return base

        # Góc nhìn Sinh viên: chỉ trả các phiên bản bài nộp của chính sinh viên đó
        cursor.execute(
            """
            SELECT s.id, s.scan_id, s.version_number, s.original_filename, s.file_size_bytes,
                   s.file_sha256, s.is_late, s.submission_status, s.teacher_grade,
                   s.teacher_feedback, s.reviewed_by, s.reviewed_at, s.is_latest, s.submitted_at,
                   dh.language, dh.label, dh.ai_probability, dh.human_probability,
                   dh.confidence, dh.word_count, dh.has_bypass_warning, dh.authorship_tier, dh.risk_level
            FROM assignment_submissions s
            LEFT JOIN detection_history dh ON s.scan_id = dh.id
            WHERE s.assignment_id = ? AND s.student_id = ?
            ORDER BY s.version_number DESC;
            """,
            (int(assignment_id), int(user_id)),
        )
        my_subs: List[Dict[str, Any]] = []
        for r in cursor.fetchall():
            ver_num = int(r[2] or 1)
            ai_prob = float(r[16]) if r[16] is not None else None
            my_subs.append({
                "id": int(r[0]),
                "scan_id": int(r[1]) if (allow_see_ai and r[1]) else None,
                "version_number": ver_num,
                "has_previous_version": ver_num > 1,
                "original_filename": r[3] or "",
                "file_size_bytes": int(r[4] or 0),
                "file_sha256": r[5] or "",
                "is_late": bool(r[6]),
                "submission_status": r[7] or "submitted",
                "teacher_grade": r[8] or "",
                "teacher_feedback": r[9] or "",
                "reviewed_by": r[10] or "",
                "reviewed_at": _fmt_dt(r[11]),
                "is_latest": bool(r[12]),
                "submitted_at": _fmt_dt(r[13]),
                "language": r[14] or "vi",
                "word_count": int(r[19] or 0),
                "verdict": (r[15] or "") if allow_see_ai else "",
                "ai_probability": round(ai_prob, 4) if (allow_see_ai and ai_prob is not None) else None,
                "human_probability": round(float(r[17]), 4) if (allow_see_ai and r[17] is not None) else None,
                "confidence": (r[18] or "") if allow_see_ai else "",
                "has_bypass_warning": bool(r[20]) if allow_see_ai else False,
                "authorship_tier": (r[21] or "") if allow_see_ai else "",
                "risk_level": (r[22] or "") if allow_see_ai else "",
                "ai_hidden_by_teacher": not allow_see_ai,
            })

        base.update({
            "my_submissions": my_subs,
            "latest_submission": my_subs[0] if my_subs else None,
        })
        return base


# ==============================================================================
# 3. KHO BÀI NỘP ĐA PHIÊN BẢN, ĐỐI CHIẾU v1->v2 & PHÊ DUYỆT
# ==============================================================================

def resolve_or_create_student_for_import(
    course_id: int,
    student_label: str,
    filename: str = "",
) -> Dict[str, Any]:
    """
    Ánh xạ tệp bài nộp nhập từ gói .ZIP vào tài khoản sinh viên thật trong SQL Server:
    1) Ưu tiên khớp theo MSSV (chuỗi 5-14 chữ số đầu tên tệp/nhãn) hoặc khớp tên trong lớp/hệ thống.
    2) Nếu sinh viên chưa có tài khoản (bài thu từ Moodle/USB ngoài), tự tạo hồ sơ sinh viên nhập khẩu
       và tự động ghi danh vào lớp học phần để hợp nhất 100% vào Classroom Drive.
    """
    import hashlib
    import unicodedata

    def _is_date_token(num_str: str) -> bool:
        if len(num_str) != 8:
            return False
        # Tránh nhận nhầm ngày YYYYMMDD (vd 20261220) hoặc DDMMYYYY (vd 20122026) thành MSSV dùng chung nhiều sinh viên
        if re.fullmatch(r"(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])", num_str):
            return True
        if re.fullmatch(r"(?:0[1-9]|[12]\d|3[01])(?:0[1-9]|1[0-2])(?:19|20)\d{2}", num_str):
            return True
        return False

    raw_label = str(student_label or "").strip() or os.path.splitext(os.path.basename(filename or "Sinh_Vien"))[0]
    code_candidates = [c for c in re.findall(r"\b(\d{5,14})\b", f"{raw_label} {filename}") if not _is_date_token(c)]
    parsed_code = code_candidates[0] if code_candidates else ""

    clean_name = raw_label
    if parsed_code:
        clean_name = re.sub(rf"\b{re.escape(parsed_code)}\b", " ", clean_name)
    clean_name = re.sub(r"[_\-]+", " ", clean_name)
    clean_name = re.sub(r"\s+", " ", clean_name).strip(" -_")
    if len(clean_name) < 2:
        clean_name = f"Sinh viên {parsed_code}" if parsed_code else (raw_label[:120] or "Sinh viên nhập .ZIP")
    clean_name = clean_name[:120]

    def _norm_key(s: str) -> str:
        nfd = unicodedata.normalize("NFD", str(s or "").strip().lower())
        no_acc = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn").replace("đ", "d")
        return re.sub(r"\s+", " ", no_acc).strip()

    target_norm = _norm_key(clean_name)

    with db.get_connection() as conn:
        cursor = conn.cursor()
        matched_row = None

        if parsed_code:
            cursor.execute(
                "SELECT TOP 1 id, email, full_name, role, academic_code FROM users WHERE role = 'student' AND is_active = 1 AND academic_code = ?;",
                (parsed_code,),
            )
            cand_row = cursor.fetchone()
            # Nếu khớp tài khoản sinh viên thật -> giữ; nếu khớp tài khoản nhập khẩu tự động thì kiểm tra trùng tên để tránh gộp nhầm 2 SV dùng chung số đề
            if cand_row:
                cand_email = str(cand_row[1] or "").lower()
                if (not cand_email.endswith("@import.veritext.local")) or (not target_norm) or (_norm_key(cand_row[2]) == target_norm):
                    matched_row = cand_row

        if not matched_row and target_norm:
            cursor.execute(
                """
                SELECT u.id, u.email, u.full_name, u.role, u.academic_code
                FROM course_enrollments e
                INNER JOIN users u ON e.student_id = u.id
                WHERE e.course_id = ? AND u.role = 'student' AND u.is_active = 1;
                """,
                (int(course_id),),
            )
            for cand in cursor.fetchall():
                if _norm_key(cand[2]) == target_norm:
                    matched_row = cand
                    break

        if matched_row:
            student_id = int(matched_row[0])
            email = matched_row[1] or ""
            full_name = matched_row[2] or clean_name
            academic_code = matched_row[4] or parsed_code
            created_new = False
        else:
            key_basis = f"{int(course_id)}|{parsed_code}|{target_norm or os.path.basename(filename).lower()}"
            digest = hashlib.sha256(key_basis.encode("utf-8")).hexdigest()[:12]
            email = f"zip_{digest}@import.veritext.local"

            cursor.execute(
                "SELECT TOP 1 id, email, full_name, role, academic_code FROM users WHERE email = ?;",
                (email,),
            )
            existing_imp = cursor.fetchone()
            if existing_imp:
                student_id = int(existing_imp[0])
                full_name = existing_imp[2] or clean_name
                academic_code = existing_imp[4] or parsed_code
                created_new = False
            else:
                random_pwd_hash = db.hash_password(secrets.token_hex(24))
                try:
                    cursor.execute(
                        """
                        INSERT INTO users (email, password_hash, full_name, role, academic_code, auth_provider)
                        OUTPUT INSERTED.id
                        VALUES (?, ?, ?, 'student', ?, 'local');
                        """,
                        (email, random_pwd_hash, clean_name, parsed_code or None),
                    )
                    student_id = int(cursor.fetchone()[0])
                    full_name = clean_name
                    academic_code = parsed_code
                    created_new = True
                except db.pyodbc.IntegrityError:
                    conn.rollback()
                    cursor.execute(
                        "SELECT TOP 1 id, email, full_name, role, academic_code FROM users WHERE email = ?;",
                        (email,),
                    )
                    race_row = cursor.fetchone()
                    if not race_row:
                        raise
                    student_id = int(race_row[0])
                    full_name = race_row[2] or clean_name
                    academic_code = race_row[4] or parsed_code
                    created_new = False

        # Tự động ghi danh vào lớp học phần nếu chưa có trong course_enrollments (chống race IntegrityError)
        cursor.execute(
            "SELECT TOP 1 id FROM course_enrollments WHERE course_id = ? AND student_id = ?;",
            (int(course_id), student_id),
        )
        if not cursor.fetchone():
            try:
                cursor.execute(
                    "INSERT INTO course_enrollments (course_id, student_id) VALUES (?, ?);",
                    (int(course_id), student_id),
                )
            except db.pyodbc.IntegrityError:
                pass
        conn.commit()

    return {
        "id": student_id,
        "email": email,
        "full_name": full_name,
        "role": "student",
        "academic_code": academic_code,
        "created_new": created_new,
    }


def create_submission(
    assignment_id: int,
    student_id: int,
    scan_id: Optional[int],
    file_meta: Dict[str, Any],
    is_late: bool = False,
    enforce_student_rules: bool = True,
) -> Dict[str, Any]:
    with db.get_connection() as conn:
        cursor = conn.cursor()
        # Khóa nguyên tử theo cặp (assignment_id, student_id) chống race condition bấm đúp / trùng is_latest=1
        cursor.execute(
            "SELECT status, allow_resubmit FROM assignments WITH (UPDLOCK, ROWLOCK) WHERE id = ?;",
            (int(assignment_id),),
        )
        asg_row = cursor.fetchone()
        if not asg_row:
            raise ValueError("Đợt bài tập không còn tồn tại.")
        if enforce_student_rules and str(asg_row[0] or "open") != "open":
            raise ValueError("Đợt bài tập này đã được Giảng viên đóng, không nhận thêm bài nộp mới.")

        cursor.execute(
            """
            SELECT COALESCE(MAX(version_number), 0), COUNT(1)
            FROM assignment_submissions WITH (UPDLOCK, HOLDLOCK)
            WHERE assignment_id = ? AND student_id = ?;
            """,
            (int(assignment_id), int(student_id)),
        )
        ver_row = cursor.fetchone()
        max_ver = int(ver_row[0] or 0)
        existing_cnt = int(ver_row[1] or 0)
        if enforce_student_rules and existing_cnt > 0 and not bool(asg_row[1]):
            raise ValueError("Đợt bài tập này chỉ cho phép nộp 1 lần duy nhất (Giảng viên đã tắt nộp lại).")

        next_ver = max_ver + 1

        # Hạ cờ is_latest của các bản nộp trước đó của sinh viên này
        cursor.execute(
            "UPDATE assignment_submissions SET is_latest = 0 WHERE assignment_id = ? AND student_id = ?;",
            (int(assignment_id), int(student_id)),
        )

        cursor.execute(
            """
            INSERT INTO assignment_submissions (
                assignment_id, student_id, scan_id, version_number,
                original_filename, stored_rel_path, file_size_bytes, file_sha256, mime_type,
                is_late, submission_status, is_latest
            )
            OUTPUT INSERTED.id, INSERTED.submitted_at
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'submitted', 1);
            """,
            (
                int(assignment_id),
                int(student_id),
                int(scan_id) if scan_id else None,
                next_ver,
                file_meta["original_filename"],
                file_meta["stored_rel_path"],
                int(file_meta["file_size_bytes"]),
                file_meta["file_sha256"],
                file_meta["mime_type"],
                1 if is_late else 0,
            ),
        )
        row = cursor.fetchone()
        sub_id = int(row[0])
        submitted_at = _fmt_dt(row[1])
        conn.commit()

    return {
        "id": sub_id,
        "assignment_id": int(assignment_id),
        "student_id": int(student_id),
        "scan_id": int(scan_id) if scan_id else None,
        "version_number": next_ver,
        "has_previous_version": next_ver > 1,
        "original_filename": file_meta["original_filename"],
        "file_size_bytes": int(file_meta["file_size_bytes"]),
        "file_sha256": file_meta["file_sha256"],
        "is_late": bool(is_late),
        "submission_status": "submitted",
        "is_latest": True,
        "submitted_at": submitted_at,
    }


def get_submission_with_access(submission_id: int, user_id: int, role: str) -> Optional[Dict[str, Any]]:
    """Lấy bài nộp kèm kiểm tra quyền sở hữu chặt chẽ (chính SV nộp hoặc GV dạy lớp)."""
    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT s.id, s.assignment_id, s.student_id, s.scan_id, s.version_number,
                   s.original_filename, s.stored_rel_path, s.file_size_bytes, s.file_sha256,
                   s.mime_type, s.is_late, s.submission_status, s.teacher_grade,
                   s.teacher_feedback, s.reviewed_by, s.reviewed_at, s.submitted_at,
                   a.teacher_id, a.course_id, a.allow_student_see_ai, a.title,
                   c.course_code, c.course_name, u.full_name, u.academic_code
            FROM assignment_submissions s
            INNER JOIN assignments a ON s.assignment_id = a.id
            INNER JOIN courses c ON a.course_id = c.id
            INNER JOIN users u ON s.student_id = u.id
            WHERE s.id = ?;
            """,
            (int(submission_id),),
        )
        r = cursor.fetchone()
        if not r:
            return None

        student_id = int(r[2])
        teacher_id = int(r[17])
        if role == "student" and student_id != int(user_id):
            return None
        if role == "teacher" and teacher_id != int(user_id):
            return None

        return {
            "id": int(r[0]),
            "assignment_id": int(r[1]),
            "student_id": student_id,
            "scan_id": int(r[3]) if r[3] else None,
            "version_number": int(r[4] or 1),
            "original_filename": r[5] or "",
            "stored_rel_path": r[6] or "",
            "file_size_bytes": int(r[7] or 0),
            "file_sha256": r[8] or "",
            "mime_type": r[9] or "application/octet-stream",
            "is_late": bool(r[10]),
            "submission_status": r[11] or "submitted",
            "teacher_grade": r[12] or "",
            "teacher_feedback": r[13] or "",
            "reviewed_by": r[14] or "",
            "reviewed_at": _fmt_dt(r[15]),
            "submitted_at": _fmt_dt(r[16]),
            "teacher_id": teacher_id,
            "course_id": int(r[18]),
            "allow_student_see_ai": bool(r[19]),
            "assignment_title": r[20] or "",
            "course_code": r[21] or "",
            "course_name": r[22] or "",
            "student_name": r[23] or "Sinh viên",
            "student_code": r[24] or "",
        }


def get_previous_submission(submission_id: int) -> Optional[Dict[str, Any]]:
    """Tìm bản nộp ngay trước đó (v_{n-1}) của cùng sinh viên trong cùng đợt bài tập để đối chiếu v1 -> v2."""
    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT assignment_id, student_id, version_number FROM assignment_submissions WHERE id = ?;",
            (int(submission_id),),
        )
        cur_row = cursor.fetchone()
        if not cur_row:
            return None
        aid, sid, ver = int(cur_row[0]), int(cur_row[1]), int(cur_row[2] or 1)
        if ver <= 1:
            return None

        cursor.execute(
            """
            SELECT TOP 1 s.id, s.scan_id, s.version_number, s.original_filename, s.submitted_at,
                         dh.ai_probability, COALESCE(dh.full_text, dh.text_snippet)
            FROM assignment_submissions s
            LEFT JOIN detection_history dh ON s.scan_id = dh.id
            WHERE s.assignment_id = ? AND s.student_id = ? AND s.version_number < ?
            ORDER BY s.version_number DESC;
            """,
            (aid, sid, ver),
        )
        prev = cursor.fetchone()
        if not prev:
            return None
        return {
            "id": int(prev[0]),
            "scan_id": int(prev[1]) if prev[1] else None,
            "version_number": int(prev[2] or 1),
            "original_filename": prev[3] or "",
            "submitted_at": _fmt_dt(prev[4]),
            "ai_probability": float(prev[5]) if prev[5] is not None else None,
            "text": str(prev[6] or ""),
        }


def is_scan_ai_hidden_for_student(scan_id: int, student_id: int) -> bool:
    """Kiểm tra lượt quét có thuộc đợt bài tập đang ẩn kết quả AI với sinh viên hay không (chống lách qua /history, /compare hoặc /report/pdf)."""
    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT TOP 1 1
            FROM assignment_submissions s
            INNER JOIN assignments a ON s.assignment_id = a.id
            WHERE s.scan_id = ? AND s.student_id = ? AND a.allow_student_see_ai = 0;
            """,
            (int(scan_id), int(student_id)),
        )
        return cursor.fetchone() is not None


def is_scan_ai_hidden_public(scan_id: int) -> bool:
    """Kiểm tra lượt quét có thuộc đợt bài tập đang ẩn kết quả AI (chặn lách qua cổng tra cứu công khai /verify/{audit_code})."""
    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT TOP 1 1
            FROM assignment_submissions s
            INNER JOIN assignments a ON s.assignment_id = a.id
            WHERE s.scan_id = ? AND a.allow_student_see_ai = 0;
            """,
            (int(scan_id),),
        )
        return cursor.fetchone() is not None


def get_submission_link_by_scan(scan_id: int) -> Optional[Dict[str, Any]]:
    """Tra cứu liên kết giữa scan_id trong detection_history với bài nộp trong assignment_submissions (phục vụ bảo vệ toàn vẹn & phân quyền duyệt)."""
    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT TOP 1 s.id, s.assignment_id, s.student_id, a.teacher_id, a.course_id,
                         a.allow_student_see_ai, c.course_code, a.title
            FROM assignment_submissions s
            INNER JOIN assignments a ON s.assignment_id = a.id
            INNER JOIN courses c ON a.course_id = c.id
            WHERE s.scan_id = ?;
            """,
            (int(scan_id),),
        )
        row = cursor.fetchone()
        if not row:
            return None
        return {
            "submission_id": int(row[0]),
            "assignment_id": int(row[1]),
            "student_id": int(row[2]),
            "teacher_id": int(row[3]),
            "course_id": int(row[4]),
            "allow_student_see_ai": bool(row[5]),
            "course_code": row[6] or "",
            "assignment_title": row[7] or "",
        }


def has_student_submitted_assignment(assignment_id: int, student_id: int) -> bool:
    """Kiểm tra sinh viên đã có ít nhất 1 bản nộp cho đợt bài tập này chưa (phục vụ kiểm tra quyền nộp lại allow_resubmit)."""
    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT TOP 1 1 FROM assignment_submissions WHERE assignment_id = ? AND student_id = ?;",
            (int(assignment_id), int(student_id)),
        )
        return cursor.fetchone() is not None


def review_submission(
    submission_id: int,
    teacher_id: int,
    reviewer_name: str,
    reviewer_org: str = "",
    submission_status: str = "approved",
    teacher_grade: Optional[str] = None,
    teacher_feedback: Optional[str] = None,
    role: str = "teacher",
) -> Optional[Dict[str, Any]]:
    """Giảng viên phê duyệt, ghi điểm & lời phê cho bài nộp -> đồng bộ hai chiều sang detection_history (PDF QR)."""
    st = str(submission_status or "approved").strip().lower()
    if st not in VALID_SUBMISSION_STATUSES:
        raise ValueError("Trạng thái duyệt không hợp lệ (chấp nhận: submitted, approved, revise, interview).")

    clean_grade = str(teacher_grade or "").strip()[:30]
    clean_fb = str(teacher_feedback or "").strip()[:2000]
    clean_reviewer = str(reviewer_name or "Giảng viên").strip()[:255]

    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT s.id, s.scan_id, a.teacher_id, c.course_code, a.title
            FROM assignment_submissions s
            INNER JOIN assignments a ON s.assignment_id = a.id
            INNER JOIN courses c ON a.course_id = c.id
            WHERE s.id = ?;
            """,
            (int(submission_id),),
        )
        row = cursor.fetchone()
        if not row:
            return None
        if role != "admin" and int(row[2]) != int(teacher_id):
            return None

        scan_id = int(row[1]) if row[1] else None
        course_code = row[3] or ""
        assign_title = row[4] or ""

        cursor.execute(
            """
            UPDATE assignment_submissions
            SET submission_status = ?,
                teacher_grade = ?,
                teacher_feedback = ?,
                reviewed_by = ?,
                reviewed_at = GETDATE()
            WHERE id = ?;
            """,
            (st, clean_grade or None, clean_fb or None, clean_reviewer, int(submission_id)),
        )

        # Đồng bộ 2 chiều nguyên tử trong cùng 1 transaction sang detection_history để xuất Biên bản PDF QR khớp 100%!
        if scan_id:
            raw_fb = db._strip_drive_note_prefix(clean_fb)
            pdf_note_parts = []
            if assign_title:
                pdf_note_parts.append(f"[{course_code} • {assign_title}]")
            if clean_grade:
                pdf_note_parts.append(f"Điểm GV: {clean_grade}")
            if raw_fb:
                pdf_note_parts.append(raw_fb)
            combined_note = (" — ".join(pdf_note_parts) if pdf_note_parts else "")[:2000]
            mapped_review_status = st if st in ("approved", "revise", "interview") else ""
            clean_org = str(reviewer_org or "").strip()[:255]
            cursor.execute(
                """
                UPDATE detection_history
                SET review_status = ?,
                    teacher_note = ?,
                    reviewed_by = ?,
                    reviewed_by_org = ?,
                    reviewed_at = GETDATE(),
                    class_code = COALESCE(NULLIF(?, ''), class_code)
                WHERE id = ?;
                """,
                (
                    mapped_review_status or None,
                    combined_note or None,
                    clean_reviewer,
                    clean_org or None,
                    str(course_code or "").strip()[:60],
                    int(scan_id),
                ),
            )

        conn.commit()

    return {
        "submission_id": int(submission_id),
        "scan_id": scan_id,
        "submission_status": st,
        "teacher_grade": clean_grade,
        "teacher_feedback": clean_fb,
        "reviewed_by": clean_reviewer,
        "reviewed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def list_open_assignments_for_student(student_id: int) -> List[Dict[str, Any]]:
    """Liệt kê tất cả đợt bài tập đang mở mà sinh viên có thể nộp hoặc nộp lại ngay từ màn Tự kiểm tra."""
    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT a.id, a.course_id, c.course_code, c.course_name, a.title, a.due_at,
                   a.threshold, a.strictness_preset, a.allow_resubmit, a.allow_student_see_ai,
                   (SELECT MAX(s.version_number) FROM assignment_submissions s
                    WHERE s.assignment_id = a.id AND s.student_id = ?) AS latest_ver
            FROM assignments a
            INNER JOIN courses c ON a.course_id = c.id
            INNER JOIN course_enrollments e ON e.course_id = c.id AND e.student_id = ?
            WHERE a.status = 'open' AND c.is_archived = 0
            ORDER BY CASE WHEN a.due_at IS NULL THEN 1 ELSE 0 END, a.due_at ASC, a.id DESC;
            """,
            (int(student_id), int(student_id)),
        )
        out: List[Dict[str, Any]] = []
        for r in cursor.fetchall():
            latest_ver = int(r[10] or 0)
            allow_resub = bool(r[8])
            if latest_ver > 0 and not allow_resub:
                continue
            out.append({
                "id": int(r[0]),
                "course_id": int(r[1]),
                "course_code": r[2] or "",
                "course_name": r[3] or "",
                "title": r[4] or "",
                "due_at": _fmt_dt(r[5]),
                "threshold": float(r[6] or 0.5),
                "strictness_preset": tfx.normalize_preset(r[7], default="balanced"),
                "preset_label": tfx.get_preset_label(r[7]),
                "allow_resubmit": allow_resub,
                "allow_student_see_ai": bool(r[9]),
                "latest_version": latest_ver,
                "next_version": latest_ver + 1,
            })
        return out


def get_notifications_summary(user_id: int, role: str) -> Dict[str, Any]:
    """
    Tổng hợp thông báo hành động trong ứng dụng (In-app Unread Badge) tính trực tiếp từ SQL Server:
    - Sinh viên: đợt bài đang mở chưa nộp + bài đã được GV yêu cầu sửa (v2) / mời trao đổi / đã duyệt.
    - Giảng viên/Admin: bài nộp mới chờ phê duyệt + bài có cảnh báo Bypass / nguy cơ AI cao.
    """
    items: List[Dict[str, Any]] = []
    with db.get_connection() as conn:
        cursor = conn.cursor()
        if role in ("teacher", "admin"):
            owner_filter = "" if role == "admin" else "AND c.teacher_id = ?"
            params = () if role == "admin" else (int(user_id),)

            cursor.execute(
                f"""
                SELECT COUNT(*),
                       SUM(CASE WHEN dh.has_bypass_warning = 1 OR dh.ai_probability >= a.threshold THEN 1 ELSE 0 END)
                FROM assignment_submissions s
                INNER JOIN assignments a ON s.assignment_id = a.id
                INNER JOIN courses c ON a.course_id = c.id
                LEFT JOIN detection_history dh ON s.scan_id = dh.id
                WHERE s.is_latest = 1 AND s.submission_status = 'submitted' AND c.is_archived = 0 {owner_filter};
                """,
                params,
            )
            cnt_row = cursor.fetchone()
            pending_review_count = int((cnt_row[0] if cnt_row else 0) or 0)
            alert_count = int((cnt_row[1] if cnt_row else 0) or 0)

            cursor.execute(
                f"""
                SELECT TOP 8 s.id, a.id, c.id, c.course_code, a.title, u.full_name,
                             s.version_number, s.submitted_at, dh.ai_probability, dh.has_bypass_warning, a.threshold
                FROM assignment_submissions s
                INNER JOIN assignments a ON s.assignment_id = a.id
                INNER JOIN courses c ON a.course_id = c.id
                INNER JOIN users u ON s.student_id = u.id
                LEFT JOIN detection_history dh ON s.scan_id = dh.id
                WHERE s.is_latest = 1 AND s.submission_status = 'submitted' AND c.is_archived = 0 {owner_filter}
                ORDER BY CASE WHEN dh.has_bypass_warning = 1 THEN 0 ELSE 1 END, s.submitted_at DESC;
                """,
                params,
            )
            for r in cursor.fetchall():
                ai_p = float(r[8] or 0.0)
                has_bp = bool(r[9])
                th = float(r[10] or 0.5)
                is_alert = has_bp or ai_p >= th
                items.append({
                    "type": "bypass_alert" if has_bp else "pending_review",
                    "tone": "danger" if has_bp else ("warning" if is_alert else "info"),
                    "title": f"[{r[3]}] {r[5]} đã nộp v{int(r[6] or 1)}",
                    "subtitle": f"{r[4]} • {round(ai_p * 100, 1)}% AI" + (" • Cảnh báo Anti-Bypass" if has_bp else " • Chờ phê duyệt"),
                    "submission_id": int(r[0]),
                    "assignment_id": int(r[1]),
                    "course_id": int(r[2]),
                    "timestamp": _fmt_dt(r[7]),
                })

            return {
                "role": role,
                "badge_count": pending_review_count,
                "pending_review_count": pending_review_count,
                "alert_count": alert_count,
                "pending_assignments_count": 0,
                "needs_revision_count": 0,
                "items": items,
            }

        # Vai trò Sinh viên
        cursor.execute(
            """
            SELECT COUNT(*)
            FROM assignments a
            INNER JOIN courses c ON a.course_id = c.id
            INNER JOIN course_enrollments e ON e.course_id = c.id AND e.student_id = ?
            WHERE a.status = 'open' AND c.is_archived = 0
              AND NOT EXISTS (
                  SELECT 1 FROM assignment_submissions s
                  WHERE s.assignment_id = a.id AND s.student_id = ?
              );
            """,
            (int(user_id), int(user_id)),
        )
        pending_assignments_count = int((cursor.fetchone()[0]) or 0)

        cursor.execute(
            """
            SELECT COUNT(*)
            FROM assignment_submissions s
            INNER JOIN assignments a ON s.assignment_id = a.id
            INNER JOIN courses c ON a.course_id = c.id
            WHERE s.student_id = ? AND s.is_latest = 1 AND c.is_archived = 0
              AND s.submission_status IN ('revise', 'interview');
            """,
            (int(user_id),),
        )
        needs_revision_count = int((cursor.fetchone()[0]) or 0)

        # Ưu tiên đưa bài cần chỉnh sửa / mời trao đổi lên đầu
        cursor.execute(
            """
            SELECT TOP 5 s.id, a.id, c.id, c.course_code, a.title, s.submission_status,
                         s.teacher_feedback, s.teacher_grade, s.reviewed_at, s.version_number
            FROM assignment_submissions s
            INNER JOIN assignments a ON s.assignment_id = a.id
            INNER JOIN courses c ON a.course_id = c.id
            WHERE s.student_id = ? AND s.is_latest = 1 AND c.is_archived = 0
              AND s.submission_status IN ('revise', 'interview', 'approved')
            ORDER BY CASE WHEN s.submission_status IN ('revise', 'interview') THEN 0 ELSE 1 END,
                     s.reviewed_at DESC;
            """,
            (int(user_id),),
        )
        for r in cursor.fetchall():
            st = r[5] or "approved"
            st_lbl = "Cần chỉnh sửa & nộp lại" if st == "revise" else ("Mời trao đổi" if st == "interview" else "Đạt yêu cầu")
            tone = "danger" if st == "interview" else ("warning" if st == "revise" else "success")
            fb_short = str(r[6] or "").strip()[:90]
            grade_txt = f"Điểm {r[7]} • " if r[7] else ""
            items.append({
                "type": st,
                "tone": tone,
                "title": f"[{r[3]}] {st_lbl} (v{int(r[9] or 1)})",
                "subtitle": f"{r[4]} • {grade_txt}{fb_short or 'Giảng viên đã cập nhật nhận xét.'}",
                "submission_id": int(r[0]),
                "assignment_id": int(r[1]),
                "course_id": int(r[2]),
                "timestamp": _fmt_dt(r[8]),
            })

        # Bổ sung các đợt bài tập đang mở chưa nộp
        cursor.execute(
            """
            SELECT TOP 5 a.id, c.id, c.course_code, a.title, a.due_at, a.created_at
            FROM assignments a
            INNER JOIN courses c ON a.course_id = c.id
            INNER JOIN course_enrollments e ON e.course_id = c.id AND e.student_id = ?
            WHERE a.status = 'open' AND c.is_archived = 0
              AND NOT EXISTS (
                  SELECT 1 FROM assignment_submissions s
                  WHERE s.assignment_id = a.id AND s.student_id = ?
              )
            ORDER BY CASE WHEN a.due_at IS NULL THEN 1 ELSE 0 END, a.due_at ASC, a.id DESC;
            """,
            (int(user_id), int(user_id)),
        )
        for r in cursor.fetchall():
            due_str = _fmt_dt(r[4]) or "Không giới hạn"
            items.append({
                "type": "open_assignment",
                "tone": "info",
                "title": f"[{r[2]}] Đợt bài chưa nộp: {r[3]}",
                "subtitle": f"Hạn nộp: {due_str} • Bấm để nộp bài ngay",
                "assignment_id": int(r[0]),
                "course_id": int(r[1]),
                "timestamp": _fmt_dt(r[5]),
            })

        return {
            "role": role,
            "badge_count": pending_assignments_count + needs_revision_count,
            "pending_assignments_count": pending_assignments_count,
            "needs_revision_count": needs_revision_count,
            "pending_review_count": 0,
            "alert_count": 0,
            "items": items[:8],
        }


# ==============================================================================
# 4. SEED LỚP HỌC & ĐỢT BÀI TẬP MẪU IDEMPOTENT (SẴN SÀNG DEMO NGAY)
# ==============================================================================

def seed_sample_classroom() -> None:
    """Tạo sẵn 1 lớp mẫu '23DTHD5' (mã VT-23D5) + 2 đợt bài tập đang mở và ghi danh sinh viên mẫu (idempotent)."""
    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE email = ?;", ("giangvien@veritext.ai",))
        t_row = cursor.fetchone()
        cursor.execute("SELECT id, academic_code, class_name FROM users WHERE email = ?;", ("sinhvien@veritext.ai",))
        s_row = cursor.fetchone()
        if not t_row:
            return

        teacher_id = int(t_row[0])
        student_id = int(s_row[0]) if s_row else None

        # Bổ sung MSSV / Lớp thực tế cho tài khoản sinh viên mẫu nếu đang trống
        if s_row and (not s_row[1] or not s_row[2]):
            cursor.execute(
                """
                UPDATE users
                SET academic_code = COALESCE(NULLIF(academic_code, ''), N'2380601838'),
                    class_name = COALESCE(NULLIF(class_name, ''), N'23DTHD5'),
                    school_name = COALESCE(NULLIF(school_name, ''), N'Đại học Công nghệ TP.HCM (HUTECH)'),
                    department_name = COALESCE(NULLIF(department_name, ''), N'Khoa Công nghệ Thông tin')
                WHERE id = ?;
                """,
                (student_id,),
            )

        cursor.execute("SELECT id FROM courses WHERE join_code = ?;", ("VT-23D5",))
        c_row = cursor.fetchone()
        if c_row:
            course_id = int(c_row[0])
        else:
            cursor.execute(
                """
                INSERT INTO courses (teacher_id, course_code, course_name, semester, join_code, description)
                OUTPUT INSERTED.id
                VALUES (?, N'23DTHD5', N'Công nghệ Phần mềm & AI Ứng dụng', N'HK1 2026-2027', N'VT-23D5',
                        N'Không gian thu bài tiểu luận và kiểm định liêm chính học thuật (VeriText AI v4).');
                """,
                (teacher_id,),
            )
            course_id = int(cursor.fetchone()[0])

        # Ghi danh sinh viên mẫu vào lớp mẫu nếu chưa ghi danh
        if student_id:
            cursor.execute(
                "SELECT 1 FROM course_enrollments WHERE course_id = ? AND student_id = ?;",
                (course_id, student_id),
            )
            if not cursor.fetchone():
                cursor.execute(
                    "INSERT INTO course_enrollments (course_id, student_id) VALUES (?, ?);",
                    (course_id, student_id),
                )

        # Tạo 2 đợt bài tập mẫu nếu lớp chưa có đợt nào
        cursor.execute("SELECT COUNT(*) FROM assignments WHERE course_id = ?;", (course_id,))
        if int(cursor.fetchone()[0] or 0) == 0:
            due1 = datetime.now() + timedelta(days=14)
            due2 = datetime.now() + timedelta(days=21)
            cursor.execute(
                """
                INSERT INTO assignments (
                    course_id, teacher_id, title, instructions, due_at,
                    threshold, strictness_preset, filter_quotes, filter_references,
                    allow_student_see_ai, allow_resubmit, status
                )
                VALUES
                    (?, ?, N'Tiểu luận Giữa kỳ — Liêm chính Học thuật & AI',
                     N'Nộp tệp tiểu luận (.DOCX hoặc .PDF, tối thiểu 150 từ). Hệ thống sẽ tự động rà soát AI và cho phép nộp lại bản sửa trước hạn nếu cần.',
                     ?, 0.50, 'balanced', 0, 1, 1, 1, 'open'),
                    (?, ?, N'Báo cáo Thực hành — Kiến trúc Phần mềm Song ngữ',
                     N'Sinh viên nộp báo cáo cá nhân dạng .DOCX, .PDF hoặc .TXT. Kết quả AI chỉ mang tính tham khảo hỗ trợ giảng viên đọc duyệt.',
                     ?, 0.50, 'balanced', 0, 1, 1, 1, 'open');
                """,
                (course_id, teacher_id, due1, course_id, teacher_id, due2),
            )
        conn.commit()
