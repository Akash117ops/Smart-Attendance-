from flask import Flask, request
from flask_cors import CORS
from config import Config
from flask_cors import CORS

app = Flask(__name__)
CORS(app)
from database import db
from models import (
    Student,
    Classroom,
    Session,
    Attendance,
    Faculty,
    AuditLog
)

from face_service import generate_student_embedding
from recognition_service import recognize_faces_in_frame

from datetime import datetime, date, time, timedelta
from sqlalchemy import func

import os
import tempfile
import cv2
import numpy as np


# =========================================================
# TIMEZONE
#
# detected_at is stored in UTC (datetime.utcnow()) in the
# database, which is correct practice. We only convert to
# IST (UTC+5:30) when FORMATTING it for API responses /
# display. Never change what's stored in the DB.
# =========================================================

IST_OFFSET = timedelta(hours=5, minutes=30)


def to_ist(utc_dt):
    """
    Convert a naive UTC datetime (as stored by
    datetime.utcnow()) to IST for display purposes.
    """

    if utc_dt is None:
        return None

    return utc_dt + IST_OFFSET


def create_app():

    app = Flask(__name__)

    # =====================================================
    # CONFIGURATION
    # =====================================================

    app.config.from_object(Config)

    CORS(app)

    db.init_app(app)

    with app.app_context():
        db.create_all()

    # =====================================================
    # HOME
    # =====================================================

    @app.route("/")
    def home():

        return {
            "project":
                "AI-Based Smart Attendance Management System",

            "status":
                "Backend and database are connected",

            "version":
                "1.0"
        }

    # =====================================================
    # GET ALL STUDENTS
    # =====================================================

    @app.route(
        "/api/students",
        methods=["GET"]
    )
    def get_students():

        try:

            students = Student.query.order_by(
                Student.student_id.desc()
            ).all()

            return {

                "students": [

                    {
                        "student_id":
                            student.student_id,

                        "usn":
                            student.usn,

                        "name":
                            student.name,

                        "email":
                            student.email,

                        "status":
                            student.status,

                        "enrollment_date":
                            (
                                student.enrollment_date.isoformat()
                                if student.enrollment_date
                                else None
                            )
                    }

                    for student in students
                ]
            }

        except Exception as error:

            print(
                "GET STUDENTS ERROR:",
                error
            )

            return {

                "success":
                    False,

                "message":
                    str(error)

            }, 500

    # =====================================================
    # ENROLL STUDENT
    # =====================================================

    @app.route(
        "/api/students/enroll",
        methods=["POST"]
    )
    def enroll_student():

        temp_files = []

        try:

            # -------------------------------------------------
            # FORM DATA
            # -------------------------------------------------

            usn = request.form.get(
                "usn",
                ""
            ).strip()

            name = request.form.get(
                "name",
                ""
            ).strip()

            email = request.form.get(
                "email",
                ""
            ).strip() or None

            # -------------------------------------------------
            # VALIDATION
            # -------------------------------------------------

            if not usn:

                return {
                    "success":
                        False,

                    "message":
                        "USN is required."
                }, 400

            if not name:

                return {
                    "success":
                        False,

                    "message":
                        "Student name is required."
                }, 400

            # -------------------------------------------------
            # DUPLICATE USN
            # -------------------------------------------------

            existing_student = Student.query.filter_by(
                usn=usn
            ).first()

            if existing_student:

                return {

                    "success":
                        False,

                    "message":
                        f"Student with USN {usn} already exists."

                }, 409

            # -------------------------------------------------
            # GET PHOTOS
            # -------------------------------------------------

            uploaded_files = request.files.getlist(
                "photos"
            )

            if not uploaded_files:

                return {

                    "success":
                        False,

                    "message":
                        "At least one face photo is required."

                }, 400

            # Maximum 5 photos

            uploaded_files = uploaded_files[:5]

            # -------------------------------------------------
            # SAVE TEMPORARY PHOTOS
            # -------------------------------------------------

            allowed_extensions = (
                ".jpg",
                ".jpeg",
                ".png",
                ".webp"
            )

            for uploaded_file in uploaded_files:

                if (
                    not uploaded_file
                    or not uploaded_file.filename
                ):
                    continue

                filename = (
                    uploaded_file.filename.lower()
                )

                if not filename.endswith(
                    allowed_extensions
                ):
                    continue

                temp_file = tempfile.NamedTemporaryFile(
                    delete=False,
                    suffix=os.path.splitext(filename)[1]
                )

                uploaded_file.save(
                    temp_file.name
                )

                temp_file.close()

                temp_files.append(
                    temp_file.name
                )

            # -------------------------------------------------
            # MINIMUM 3 PHOTOS
            # -------------------------------------------------

            if len(temp_files) < 3:

                return {

                    "success":
                        False,

                    "message":
                        (
                            "At least 3 valid face photos "
                            "are required."
                        )

                }, 400

            # -------------------------------------------------
            # FACE EMBEDDING
            # -------------------------------------------------

            print()
            print("=" * 60)
            print("FACE ENROLLMENT")
            print("=" * 60)

            print(
                f"USN: {usn}"
            )

            print(
                f"Name: {name}"
            )

            print(
                f"Photos received: {len(temp_files)}"
            )

            print()

            embedding_bytes, processed_count = (
                generate_student_embedding(
                    temp_files
                )
            )

            if processed_count < 1:

                return {

                    "success":
                        False,

                    "message":
                        (
                            "No valid face embeddings "
                            "could be generated."
                        )

                }, 400

            # -------------------------------------------------
            # CREATE STUDENT
            # -------------------------------------------------

            student = Student(

                usn=usn,

                name=name,

                email=email,

                face_embedding=embedding_bytes,

                status="ACTIVE"
            )

            db.session.add(
                student
            )

            db.session.commit()

            # -------------------------------------------------
            # SUCCESS LOG
            # -------------------------------------------------

            print()
            print(
                "Enrollment successful!"
            )

            print(
                f"Student ID: {student.student_id}"
            )

            print(
                f"USN: {student.usn}"
            )

            print(
                f"Name: {student.name}"
            )

            print(
                f"Photos processed: {processed_count}"
            )

            print(
                "Embedding dimensions: 512"
            )

            print(
                "Saved to MySQL: YES"
            )

            print(
                "=" * 60
            )

            print()

            return {

                "success":
                    True,

                "message":
                    "Student enrolled successfully.",

                "student": {

                    "student_id":
                        student.student_id,

                    "usn":
                        student.usn,

                    "name":
                        student.name,

                    "email":
                        student.email,

                    "status":
                        student.status,

                    "enrollment_date":
                        (
                            student.enrollment_date.isoformat()
                            if student.enrollment_date
                            else None
                        )
                },

                "embedding": {

                    "dimensions":
                        512,

                    "photos_processed":
                        processed_count
                }

            }, 201

        except Exception as error:

            db.session.rollback()

            print()
            print(
                "ENROLLMENT ERROR:"
            )

            print(
                error
            )

            print()

            return {

                "success":
                    False,

                "message":
                    str(error)

            }, 500

        finally:

            # -------------------------------------------------
            # DELETE TEMP FILES
            # -------------------------------------------------

            for file_path in temp_files:

                try:

                    if os.path.exists(
                        file_path
                    ):

                        os.remove(
                            file_path
                        )

                except Exception as cleanup_error:

                    print(
                        "Temporary file cleanup failed:",
                        cleanup_error
                    )

    # =====================================================
    # DELETE STUDENT
    # =====================================================

    @app.route(
        "/api/students/<int:student_id>",
        methods=["DELETE"]
    )
    def delete_student(student_id):

        try:

            student = Student.query.filter_by(
                student_id=student_id
            ).first()

            if not student:

                return {

                    "success":
                        False,

                    "message":
                        "Student not found."

                }, 404

            student_name = student.name
            student_usn = student.usn

            # -------------------------------------------------
            # DELETE ATTENDANCE RECORDS
            # -------------------------------------------------

            Attendance.query.filter_by(
                student_id=student_id
            ).delete()

            # -------------------------------------------------
            # DELETE STUDENT
            # -------------------------------------------------

            db.session.delete(
                student
            )

            db.session.commit()

            print(
                f"STUDENT DELETED: "
                f"{student_name} "
                f"({student_usn}) "
                f"id={student_id}"
            )

            return {

                "success":
                    True,

                "message":
                    (
                        f"Student {student_name} "
                        f"deleted successfully."
                    ),

                "student_id":
                    student_id
            }

        except Exception as error:

            db.session.rollback()

            print(
                "DELETE STUDENT ERROR:",
                error
            )

            return {

                "success":
                    False,

                "message":
                    str(error)

            }, 500

    # =====================================================
    # START ATTENDANCE SESSION
    # =====================================================

    @app.route(
        "/api/sessions/start",
        methods=["POST"]
    )
    def start_session():

        try:

            data = request.get_json() or {}

            classroom_id = data.get(
                "classroom_id"
            )

            period_number = data.get(
                "period_number"
            )

            # -------------------------------------------------
            # VALIDATION
            # -------------------------------------------------

            if not classroom_id:

                return {

                    "success":
                        False,

                    "message":
                        "Classroom ID is required."

                }, 400

            if not period_number:

                return {

                    "success":
                        False,

                    "message":
                        "Period number is required."

                }, 400

            # -------------------------------------------------
            # CLASSROOM
            # -------------------------------------------------

            classroom = Classroom.query.filter_by(
                classroom_id=classroom_id
            ).first()

            if not classroom:

                return {

                    "success":
                        False,

                    "message":
                        "Classroom not found."

                }, 404

            today = date.today()

            # -------------------------------------------------
            # CHECK EXISTING SESSION
            # -------------------------------------------------

            existing = Session.query.filter_by(

                classroom_id=
                    classroom_id,

                period_number=
                    period_number,

                date=
                    today

            ).first()

            if existing:

                existing.status = "ACTIVE"

                db.session.commit()

                return {

                    "success":
                        True,

                    "message":
                        "Existing session activated.",

                    "session": {

                        "session_id":
                            existing.session_id,

                        "classroom_id":
                            existing.classroom_id,

                        "period_number":
                            existing.period_number,

                        "date":
                            str(existing.date),

                        "status":
                            existing.status
                    }
                }

            # -------------------------------------------------
            # CREATE SESSION
            # -------------------------------------------------

            new_session = Session(

                classroom_id=
                    classroom_id,

                period_number=
                    period_number,

                date=
                    today,

                start_time=
                    datetime.now().time(),

                end_time=
                    time(
                        23,
                        59,
                        59
                    ),

                status=
                    "ACTIVE"
            )

            db.session.add(
                new_session
            )

            db.session.commit()

            return {

                "success":
                    True,

                "message":
                    "Attendance session started.",

                "session": {

                    "session_id":
                        new_session.session_id,

                    "classroom_id":
                        new_session.classroom_id,

                    "period_number":
                        new_session.period_number,

                    "date":
                        str(new_session.date),

                    "status":
                        new_session.status
                }

            }, 201

        except Exception as error:

            db.session.rollback()

            print(
                "SESSION START ERROR:",
                error
            )

            return {

                "success":
                    False,

                "message":
                    str(error)

            }, 500

    # =====================================================
    # STOP ATTENDANCE SESSION
    # =====================================================

    @app.route(
        "/api/sessions/<int:session_id>/stop",
        methods=["POST"]
    )
    def stop_session(session_id):

        try:

            session = Session.query.filter_by(
                session_id=session_id
            ).first()

            if not session:

                return {

                    "success":
                        False,

                    "message":
                        "Session not found."

                }, 404

            session.status = "COMPLETED"

            session.end_time = (
                datetime.now().time()
            )

            db.session.commit()

            return {

                "success":
                    True,

                "message":
                    "Session stopped.",

                "session_id":
                    session.session_id
            }

        except Exception as error:

            db.session.rollback()

            print(
                "SESSION STOP ERROR:",
                error
            )

            return {

                "success":
                    False,

                "message":
                    str(error)

            }, 500

    # =====================================================
    # RECOGNIZE MULTIPLE FACES + MARK ATTENDANCE
    # =====================================================

    @app.route(
        "/api/attendance/recognize",
        methods=["POST"]
    )
    def recognize_attendance():

        try:

            # =================================================
            # SESSION ID
            # =================================================

            session_id = request.form.get(
                "session_id"
            )

            if not session_id:

                return {

                    "success":
                        False,

                    "message":
                        "Session ID is required."

                }, 400

            # =================================================
            # ACTIVE SESSION
            # =================================================

            session = Session.query.filter_by(

                session_id=
                    session_id,

                status=
                    "ACTIVE"

            ).first()

            if not session:

                return {

                    "success":
                        False,

                    "message":
                        "Active session not found."

                }, 404

            # =================================================
            # IMAGE
            # =================================================

            image_file = request.files.get(
                "image"
            )

            if not image_file:

                return {

                    "success":
                        False,

                    "message":
                        "Camera image is required."

                }, 400

            # =================================================
            # CONVERT UPLOADED IMAGE TO OPENCV IMAGE
            # =================================================

            image_bytes = image_file.read()

            if not image_bytes:

                return {

                    "success":
                        False,

                    "message":
                        "Empty camera image."

                }, 400

            image_array = np.frombuffer(
                image_bytes,
                dtype=np.uint8
            )

            frame = cv2.imdecode(
                image_array,
                cv2.IMREAD_COLOR
            )

            if frame is None:

                return {

                    "success":
                        False,

                    "message":
                        "Could not decode camera image."

                }, 400

            # =================================================
            # GET ACTIVE STUDENTS
            # =================================================

            students = Student.query.filter_by(
                status="ACTIVE"
            ).all()

            if not students:

                return {

                    "success":
                        False,

                    "message":
                        "No active students are enrolled."

                }, 400

            # =================================================
            # MULTI-FACE RECOGNITION
            # =================================================

            result = recognize_faces_in_frame(
                frame,
                students
            )

            # =================================================
            # MINIMUM 3 FACES NOT REACHED
            # =================================================

            if not result.get(
                "ready",
                False
            ):

                return {

                    "success":
                        True,

                    "ready":
                        False,

                    "face_count":
                        result.get(
                            "face_count",
                            0
                        ),

                    "minimum_faces":
                        result.get(
                            "minimum_faces",
                            3
                        ),

                    "message":
                        result.get(
                            "message",
                            "Minimum faces not detected."
                        ),

                    "faces":
                        []
                }

            # =================================================
            # PROCESS EVERY DETECTED FACE
            # =================================================

            attendance_results = []

            matched_count = 0
            marked_count = 0
            already_marked_count = 0
            spoof_count = 0
            unknown_count = 0

            for face in result.get(
                "faces",
                []
            ):

                # -------------------------------------------------
                # SPOOF
                # -------------------------------------------------

                if face.get(
                    "status"
                ) == "SPOOF":

                    spoof_count += 1

                    attendance_results.append({

                        "face_index":
                            face.get(
                                "face_index"
                            ),

                        "status":
                            "SPOOF",

                        "is_real":
                            False,

                        "antispoof_score":
                            face.get(
                                "antispoof_score"
                            ),

                        "matched":
                            False
                    })

                    continue

                # -------------------------------------------------
                # UNKNOWN REAL FACE
                # -------------------------------------------------

                if not face.get(
                    "matched",
                    False
                ):

                    unknown_count += 1

                    attendance_results.append({

                        "face_index":
                            face.get(
                                "face_index"
                            ),

                        "status":
                            "UNKNOWN",

                        "is_real":
                            face.get(
                                "is_real",
                                False
                            ),

                        "antispoof_score":
                            face.get(
                                "antispoof_score"
                            ),

                        "matched":
                            False,

                        "distance":
                            face.get(
                                "distance"
                            )
                    })

                    continue

                # -------------------------------------------------
                # MATCHED STUDENT
                # -------------------------------------------------

                student = face.get(
                    "student"
                )

                if not student:
                    continue

                matched_count += 1

                distance = face.get(
                    "distance"
                )

                # -------------------------------------------------
                # DUPLICATE CHECK
                # -------------------------------------------------

                existing_attendance = (
                    Attendance.query.filter_by(

                        student_id=
                            student.student_id,

                        session_id=
                            session.session_id

                    ).first()
                )

                # -------------------------------------------------
                # ALREADY MARKED
                # -------------------------------------------------

                if existing_attendance:

                    already_marked_count += 1

                    attendance_results.append({

                        "face_index":
                            face.get(
                                "face_index"
                            ),

                        "status":
                            "ALREADY_MARKED",

                        "is_real":
                            True,

                        "antispoof_score":
                            face.get(
                                "antispoof_score"
                            ),

                        "matched":
                            True,

                        "student": {

                            "student_id":
                                student.student_id,

                            "usn":
                                student.usn,

                            "name":
                                student.name
                        },

                        "distance":
                            distance
                    })

                    continue

                # -------------------------------------------------
                # MARK ATTENDANCE
                # -------------------------------------------------

                confidence = max(
                    0,
                    min(
                        100,
                        (1 - distance) * 100
                    )
                )

                attendance = Attendance(

                    student_id=
                        student.student_id,

                    session_id=
                        session.session_id,

                    detected_at=
                        datetime.utcnow(),

                    confidence=
                        confidence,

                    embedding_distance=
                        distance,

                    liveness_score=
                        face.get(
                            "antispoof_score"
                        ),

                    status=
                        "PRESENT",

                    marked_by=
                        "SYSTEM"
                )

                db.session.add(
                    attendance
                )

                marked_count += 1

                attendance_results.append({

                    "face_index":
                        face.get(
                            "face_index"
                        ),

                    "status":
                        "MARKED",

                    "is_real":
                        True,

                    "antispoof_score":
                        face.get(
                            "antispoof_score"
                        ),

                    "matched":
                        True,

                    "student": {

                        "student_id":
                            student.student_id,

                        "usn":
                            student.usn,

                        "name":
                            student.name
                    },

                    "distance":
                        distance,

                    "confidence":
                        confidence
                })

                print(
                    f"ATTENDANCE MARKED: "
                    f"{student.name} "
                    f"({student.usn}) "
                    f"distance={distance:.4f} "
                    f"confidence={confidence:.2f}%"
                )

            # =================================================
            # COMMIT ALL ATTENDANCE RECORDS
            # =================================================

            db.session.commit()

            # =================================================
            # RESPONSE
            # =================================================

            return {

                "success":
                    True,

                "ready":
                    True,

                "face_count":
                    result.get(
                        "face_count",
                        0
                    ),

                "minimum_faces":
                    result.get(
                        "minimum_faces",
                        3
                    ),

                "matched_count":
                    matched_count,

                "marked_count":
                    marked_count,

                "already_marked_count":
                    already_marked_count,

                "unknown_count":
                    unknown_count,

                "spoof_count":
                    spoof_count,

                "message":
                    "Classroom recognition completed.",

                "faces":
                    attendance_results
            }

        except Exception as error:

            db.session.rollback()

            print()
            print(
                "RECOGNITION ERROR:"
            )

            print(
                error
            )

            import traceback

            traceback.print_exc()

            return {

                "success":
                    False,

                "message":
                    str(error)

            }, 500

    # =====================================================
    # GET ATTENDANCE RECORDS
    #
    # NOTE: detected_at is stored in UTC in the database
    # (datetime.utcnow()). We convert to IST here, only
    # for display, using to_ist(). The stored value in
    # MySQL is never changed.
    # =====================================================

    @app.route(
        "/api/attendance",
        methods=["GET"]
    )
    def get_attendance():

        try:

            records = Attendance.query.order_by(
                Attendance.detected_at.desc()
            ).all()

            return {

                "attendance": [

                    {

                        "attendance_id":
                            record.attendance_id,

                        "student_id":
                            record.student_id,

                        "student_name":
                            record.student.name,

                        "usn":
                            record.student.usn,

                        "session_id":
                            record.session_id,

                        "classroom": (

                            record.session.classroom.classroom_name

                            if record.session.classroom

                            else None
                        ),

                        "period_number":
                            record.session.period_number,

                        "date":
                            str(
                                record.session.date
                            ),

                        "time":
                            to_ist(
                                record.detected_at
                            ).strftime(
                                "%I:%M:%S %p"
                            ),

                        "confidence":
                            record.confidence,

                        "distance":
                            record.embedding_distance,

                        "status":
                            record.status
                    }

                    for record in records
                ]
            }

        except Exception as error:

            print(
                "GET ATTENDANCE ERROR:",
                error
            )

            return {

                "success":
                    False,

                "message":
                    str(error)

            }, 500


    # =====================================================
    # MONTHLY ATTENDANCE REPORT
    # =====================================================

    @app.route(
        "/api/reports/monthly",
        methods=["GET"]
    )
    def monthly_report():

        try:

            # -------------------------------------------------
            # GET MONTH AND YEAR
            # -------------------------------------------------

            month = request.args.get("month", type=int)
            year = request.args.get("year", type=int)

            today = date.today()

            if not month:
                month = today.month

            if not year:
                year = today.year

            # -------------------------------------------------
            # VALIDATE MONTH
            # -------------------------------------------------

            if month < 1 or month > 12:

                return {
                    "success": False,
                    "message": "Month must be between 1 and 12."
                }, 400

            # -------------------------------------------------
            # VALIDATE YEAR
            # -------------------------------------------------

            if year < 2020 or year > 2100:

                return {
                    "success": False,
                    "message": "Invalid year."
                }, 400

            # -------------------------------------------------
            # GET ALL SESSIONS FOR SELECTED MONTH
            # -------------------------------------------------

            sessions = Session.query.filter(
                func.extract(
                    "month",
                    Session.date
                ) == month,

                func.extract(
                    "year",
                    Session.date
                ) == year
            ).all()

            total_sessions = len(sessions)

            session_ids = [
                session.session_id
                for session in sessions
            ]

            # -------------------------------------------------
            # GET ACTIVE STUDENTS
            # -------------------------------------------------

            students = Student.query.filter_by(
                status="ACTIVE"
            ).order_by(
                Student.name.asc()
            ).all()

            total_students = len(students)

            # -------------------------------------------------
            # NO SESSIONS
            # -------------------------------------------------

            if total_sessions == 0:

                return {

                    "success": True,

                    "report": {

                        "month": month,
                        "year": year,

                        "total_students":
                            total_students,

                        "total_sessions":
                            0,

                        "total_attendance":
                            0,

                        "overall_attendance_rate":
                            0,

                        "students": []

                    },

                    "message":
                        "No attendance sessions found for this month."

                }

            # -------------------------------------------------
            # GET ATTENDANCE RECORDS
            # -------------------------------------------------

            attendance_records = []

            if session_ids:

                attendance_records = Attendance.query.filter(
                    Attendance.session_id.in_(session_ids)
                ).all()

            # -------------------------------------------------
            # TOTAL PRESENT RECORDS
            # -------------------------------------------------

            total_attendance = len(
                attendance_records
            )

            # -------------------------------------------------
            # BUILD STUDENT-WISE REPORT
            # -------------------------------------------------

            student_report = []

            for student in students:

                present_count = 0

                for record in attendance_records:

                    if (
                        record.student_id
                        == student.student_id
                        and str(record.status).upper()
                        == "PRESENT"
                    ):

                        present_count += 1

                absent_count = (
                    total_sessions
                    - present_count
                )

                attendance_percentage = round(
                    (
                        present_count
                        / total_sessions
                    ) * 100,
                    1
                )

                student_report.append({

                    "student_id":
                        student.student_id,

                    "name":
                        student.name,

                    "usn":
                        student.usn,

                    "present":
                        present_count,

                    "absent":
                        absent_count,

                    "total_sessions":
                        total_sessions,

                    "attendance_percentage":
                        attendance_percentage

                })

            # -------------------------------------------------
            # OVERALL ATTENDANCE RATE
            # -------------------------------------------------

            possible_attendance = (
                total_students
                * total_sessions
            )

            overall_attendance_rate = 0

            if possible_attendance > 0:

                overall_attendance_rate = round(
                    (
                        total_attendance
                        / possible_attendance
                    ) * 100,
                    1
                )

            # -------------------------------------------------
            # RETURN REPORT
            # -------------------------------------------------

            return {

                "success": True,

                "report": {

                    "month":
                        month,

                    "year":
                        year,

                    "total_students":
                        total_students,

                    "total_sessions":
                        total_sessions,

                    "total_attendance":
                        total_attendance,

                    "overall_attendance_rate":
                        overall_attendance_rate,

                    "students":
                        student_report

                }

            }

        except Exception as error:

            print(
                "MONTHLY REPORT ERROR:",
                error
            )

            return {

                "success": False,

                "message":
                    str(error)

            }, 500

    # =====================================================
    # GET CLASSROOMS
    # =====================================================

    @app.route(
        "/api/classrooms",
        methods=["GET"]
    )
    def get_classrooms():

        try:

            classrooms = Classroom.query.order_by(
                Classroom.classroom_id.asc()
            ).all()

            return {

                "classrooms": [

                    {

                        "classroom_id":
                            classroom.classroom_id,

                        "classroom_name":
                            classroom.classroom_name,

                        "camera_source":
                            classroom.camera_source,

                        "capacity":
                            classroom.capacity,

                        "status":
                            classroom.status
                    }

                    for classroom in classrooms
                ]
            }

        except Exception as error:

            print(
                "GET CLASSROOMS ERROR:",
                error
            )

            return {

                "success":
                    False,

                "message":
                    str(error)

            }, 500

    # =====================================================
    # ADD CLASSROOM
    # =====================================================

    @app.route("/api/classrooms", methods=["POST"])
    def add_classroom():

        try:
            data = request.get_json(silent=True) or {}

            classroom_name = str(
                data.get("classroom_name", "")
            ).strip()

            camera_source = data.get("camera_source")
            capacity = data.get("capacity")

            if not classroom_name:
                return {
                    "success": False,
                    "message": "Classroom name is required."
                }, 400

            if len(classroom_name) > 50:
                return {
                    "success": False,
                    "message": "Classroom name cannot exceed 50 characters."
                }, 400

            existing = Classroom.query.filter_by(
                classroom_name=classroom_name
            ).first()

            if existing:
                return {
                    "success": False,
                    "message": "Classroom already exists."
                }, 409

            if capacity is not None:
                if isinstance(capacity, bool):
                    return {
                        "success": False,
                        "message": "Capacity must be a positive integer."
                    }, 400

                try:
                    capacity = int(capacity)
                except (TypeError, ValueError):
                    return {
                        "success": False,
                        "message": "Capacity must be a positive integer."
                    }, 400

                if capacity <= 0:
                    return {
                        "success": False,
                        "message": "Capacity must be greater than zero."
                    }, 400

            if camera_source is not None:
                camera_source = str(camera_source).strip() or None

                if camera_source and len(camera_source) > 255:
                    return {
                        "success": False,
                        "message": "Camera source is too long."
                    }, 400

            classroom = Classroom(
                classroom_name=classroom_name,
                camera_source=camera_source,
                capacity=capacity,
                status="ACTIVE"
            )

            db.session.add(classroom)
            db.session.commit()

            return {
                "success": True,
                "message": "Classroom added successfully.",
                "classroom_id": classroom.classroom_id
            }, 201

        except Exception as error:
            db.session.rollback()
            print("ADD CLASSROOM ERROR:", error)

            return {
                "success": False,
                "message": "Unable to add classroom."
            }, 500


    # =====================================================
    # UPDATE CLASSROOM
    # =====================================================

    @app.route("/api/classrooms/<int:classroom_id>", methods=["PUT"])
    def update_classroom(classroom_id):

        try:
            classroom = db.session.get(
                Classroom, classroom_id
            )

            if not classroom:
                return {
                    "success": False,
                    "message": "Classroom not found."
                }, 404

            data = request.get_json(silent=True) or {}

            if "classroom_name" in data:
                name = str(data["classroom_name"]).strip()

                if not name or len(name) > 50:
                    return {
                        "success": False,
                        "message": "Enter a valid classroom name (maximum 50 characters)."
                    }, 400

                duplicate = Classroom.query.filter(
                    Classroom.classroom_name == name,
                    Classroom.classroom_id != classroom_id
                ).first()

                if duplicate:
                    return {
                        "success": False,
                        "message": "Another classroom already uses this name."
                    }, 409

                classroom.classroom_name = name

            if "camera_source" in data:
                camera_source = data["camera_source"]

                if camera_source is not None:
                    camera_source = str(camera_source).strip() or None

                    if camera_source and len(camera_source) > 255:
                        return {
                            "success": False,
                            "message": "Camera source is too long."
                        }, 400

                classroom.camera_source = camera_source

            if "capacity" in data:
                capacity = data["capacity"]

                if capacity is not None:
                    if isinstance(capacity, bool):
                        return {
                            "success": False,
                            "message": "Capacity must be a positive integer."
                        }, 400

                    try:
                        capacity = int(capacity)
                    except (TypeError, ValueError):
                        return {
                            "success": False,
                            "message": "Capacity must be a positive integer."
                        }, 400

                    if capacity <= 0:
                        return {
                            "success": False,
                            "message": "Capacity must be greater than zero."
                        }, 400

                classroom.capacity = capacity

            if "status" in data:
                status = str(data["status"]).strip().upper()

                if status not in ("ACTIVE", "INACTIVE"):
                    return {
                        "success": False,
                        "message": "Status must be ACTIVE or INACTIVE."
                    }, 400

                classroom.status = status

            db.session.commit()

            return {
                "success": True,
                "message": "Classroom updated successfully."
            }, 200

        except Exception as error:
            db.session.rollback()
            print("UPDATE CLASSROOM ERROR:", error)

            return {
                "success": False,
                "message": "Unable to update classroom."
            }, 500


    # =====================================================
    # DELETE CLASSROOM
    # =====================================================

    @app.route("/api/classrooms/<int:classroom_id>", methods=["DELETE"])
    def delete_classroom(classroom_id):

        try:
            classroom = db.session.get(
                Classroom, classroom_id
            )

            if not classroom:
                return {
                    "success": False,
                    "message": "Classroom not found."
                }, 404

            linked_sessions = Session.query.filter_by(
                classroom_id=classroom_id
            ).count()

            if linked_sessions > 0:
                return {
                    "success": False,
                    "message": (
                        "This classroom cannot be deleted because "
                        "it has linked sessions. Set it to INACTIVE instead."
                    ),
                    "linked_sessions": linked_sessions
                }, 409

            db.session.delete(classroom)
            db.session.commit()

            return {
                "success": True,
                "message": "Classroom deleted successfully."
            }, 200

        except Exception as error:
            db.session.rollback()
            print("DELETE CLASSROOM ERROR:", error)

            return {
                "success": False,
                "message": "Unable to delete classroom."
            }, 500


    # =====================================================
    # GET SESSIONS
    # =====================================================

    @app.route(
        "/api/sessions",
        methods=["GET"]
    )
    def get_sessions():

        try:

            sessions = Session.query.order_by(
                Session.date.desc(),
                Session.session_id.desc()
            ).all()

            return {

                "sessions": [

                    {

                        "session_id":
                            session.session_id,

                        "classroom_id":
                            session.classroom_id,

                        "classroom_name": (

                            session.classroom.classroom_name

                            if session.classroom

                            else None
                        ),

                        "period_number":
                            session.period_number,

                        "date":
                            str(
                                session.date
                            ),

                        "start_time": (

                            session.start_time.strftime(
                                "%H:%M:%S"
                            )

                            if session.start_time

                            else None
                        ),

                        "end_time": (

                            session.end_time.strftime(
                                "%H:%M:%S"
                            )

                            if session.end_time

                            else None
                        ),

                        "status":
                            session.status
                    }

                    for session in sessions
                ]
            }

        except Exception as error:

            print(
                "GET SESSIONS ERROR:",
                error
            )

            return {

                "success":
                    False,

                "message":
                    str(error)

            }, 500

    # =====================================================
    # GET DASHBOARD SUMMARY
    # =====================================================

    @app.route(
        "/api/dashboard",
        methods=["GET"]
    )
    def dashboard():

        try:

            total_students = Student.query.filter_by(
                status="ACTIVE"
            ).count()

            today = date.today()

            today_attendance = (
                Attendance.query
                .join(Session)
                .filter(
                    Session.date == today,
                    Attendance.status == "PRESENT"
                )
                .count()
            )

            active_session = Session.query.filter_by(
                status="ACTIVE"
            ).order_by(
                Session.session_id.desc()
            ).first()

            attendance_rate = 0

            if total_students > 0:

                attendance_rate = round(

                    (
                        today_attendance
                        / total_students
                    ) * 100,

                    1
                )

            return {

                "success":
                    True,

                "total_students":
                    total_students,

                "today_attendance":
                    today_attendance,

                "attendance_rate":
                    attendance_rate,

                "active_session": (

                    {

                        "session_id":
                            active_session.session_id,

                        "classroom_id":
                            active_session.classroom_id,

                        "classroom_name": (

                            active_session.classroom.classroom_name

                            if active_session.classroom

                            else None
                        ),

                        "period_number":
                            active_session.period_number,

                        "status":
                            active_session.status
                    }

                    if active_session

                    else None
                )
            }

        except Exception as error:

            print(
                "DASHBOARD ERROR:",
                error
            )

            return {

                "success":
                    False,

                "message":
                    str(error)

            }, 500

    # =====================================================
    # RETURN APP
    # =====================================================

    return app


# =========================================================
# CREATE APP
# =========================================================

app = create_app()


# =========================================================
# RUN SERVER
# =========================================================

if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )