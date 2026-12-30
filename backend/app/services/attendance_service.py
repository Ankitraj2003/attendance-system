from datetime import datetime, date, time, timezone, timedelta
from typing import Optional, Tuple, Dict, Any, List
from zoneinfo import ZoneInfo
from sqlalchemy.orm import Session, selectinload
from fastapi import HTTPException, status
import json

from app.config import settings
from app.models import AttendanceRecord, Employee, WorkSchedule, AuditLog, Notification, LeaveRequest
from app.services.event_service import broadcaster

def get_company_tz():
    try:
        return ZoneInfo(settings.COMPANY_TIMEZONE)
    except Exception:
        try:
            return ZoneInfo("Asia/Kolkata")
        except Exception:
            return timezone(timedelta(hours=5, minutes=30))

AUTO_CHECKOUT_TIME = time(settings.AUTO_CHECKOUT_HOUR, settings.AUTO_CHECKOUT_MINUTE)

def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize any datetime to timezone-aware UTC; naive values from SQLite are treated as UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)

def get_current_company_date_and_time() -> Tuple[date, datetime]:
    tz = get_company_tz()
    now_utc = datetime.now(timezone.utc)
    return now_utc.astimezone(tz).date(), now_utc

def calculate_working_hours(check_in: datetime, check_out: datetime) -> float:
    if not check_in or not check_out:
        return 0.0
    cin_utc = ensure_utc(check_in)
    cout_utc = ensure_utc(check_out)
    if cout_utc <= cin_utc:
        return 0.0
    diff = cout_utc - cin_utc
    return round(diff.total_seconds() / 3600.0, 2)

def check_lateness(check_in_local: datetime, schedule: Optional[WorkSchedule]) -> bool:
    if not schedule or not schedule.start_time:
        return False
    try:
        sched_h, sched_m = map(int, schedule.start_time.split(":")[:2])
        sched_time = time(sched_h, sched_m)
        sched_dt = datetime.combine(check_in_local.date(), sched_time, tzinfo=check_in_local.tzinfo)
        grace_limit = sched_dt + timedelta(minutes=schedule.late_arrival_threshold_minutes)
        return check_in_local > grace_limit
    except Exception:
        return False

def check_early_departure(check_out_local: datetime, schedule: Optional[WorkSchedule]) -> bool:
    if not schedule or not schedule.end_time:
        return False
    try:
        sched_h, sched_m = map(int, schedule.end_time.split(":")[:2])
        sched_time = time(sched_h, sched_m)
        sched_dt = datetime.combine(check_out_local.date(), sched_time, tzinfo=check_out_local.tzinfo)
        return check_out_local < sched_dt
    except Exception:
        return False

class AttendanceService:
    @staticmethod
    def process_check_in(
        db: Session, 
        employee: Employee, 
        day_type: str = "FULL_DAY"
    ) -> AttendanceRecord:
        AttendanceService.auto_checkout_overdue_records(db, employee_id=employee.employee_id)
        current_date, now_utc = get_current_company_date_and_time()
        tz = get_company_tz()
        local_now = datetime.now(tz)

        # Check if employee has an approved leave for today
        approved_leave = db.query(LeaveRequest).filter(
            LeaveRequest.employee_id == employee.employee_id,
            LeaveRequest.status == "APPROVED",
            LeaveRequest.start_date <= current_date,
            LeaveRequest.end_date >= current_date
        ).first()
        if approved_leave:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Your leave request has been approved for today. Check-in is not required."
            )

        # Check if record already exists for today
        existing = db.query(AttendanceRecord).filter(
            AttendanceRecord.employee_id == employee.employee_id,
            AttendanceRecord.attendance_date == current_date
        ).with_for_update().first()

        if existing:
            # If already marked on leave or absent
            if existing.attendance_classification == "ON_LEAVE":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Your leave request has been approved for today. Check-in is not required."
                )
            if existing.attendance_classification == "ABSENT":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Attendance already marked as ABSENT for today. Administrative review required."
                )
            if existing.check_in_timestamp:
                # Idempotent response: return existing record
                return existing

        schedule = employee.schedule
        is_late = check_lateness(local_now, schedule)

        if not existing:
            classification = "PRESENT" if day_type == "FULL_DAY" else "HALF_DAY"
            record = AttendanceRecord(
                employee_id=employee.employee_id,
                attendance_date=current_date,
                attendance_classification=classification,
                day_type=day_type,
                check_in_timestamp=now_utc,
                check_out_timestamp=None,
                recorded_working_duration=None,
                is_late=is_late,
                is_early_departure=False,
                is_incomplete=True,
                schedule_id=schedule.id if schedule else None
            )
            db.add(record)
            db.commit()
            db.refresh(record)
            return record
        else:
            existing.check_in_timestamp = now_utc
            existing.is_late = is_late
            existing.is_incomplete = True
            existing.day_type = day_type
            db.commit()
            db.refresh(existing)
            return existing

    @staticmethod
    def auto_checkout_overdue_records(
        db: Session,
        now_utc: Optional[datetime] = None,
        employee_id: Optional[str] = None,
        effective_date: Optional[date] = None,
    ) -> List[AttendanceRecord]:
        """Automatically check out open check-in records at 20:00 IST for effective_date and future days only."""
        tz = get_company_tz()
        current_utc = ensure_utc(now_utc) if now_utc is not None else datetime.now(timezone.utc)
        local_now = current_utc.astimezone(tz)
        curr_date = local_now.date()
        eff_date = effective_date or settings.AUTO_CHECKOUT_EFFECTIVE_DATE
        cutoff_t = time(settings.AUTO_CHECKOUT_HOUR, settings.AUTO_CHECKOUT_MINUTE)
        max_date = curr_date if local_now.time() >= cutoff_t else (curr_date - timedelta(days=1))

        if max_date < eff_date:
            return []

        # Use selectinload (no LEFT OUTER JOIN) + of=AttendanceRecord so PostgreSQL allows FOR UPDATE SKIP LOCKED.
        query = db.query(AttendanceRecord).options(
            selectinload(AttendanceRecord.employee).selectinload(Employee.schedule)
        ).filter(
            AttendanceRecord.check_in_timestamp.isnot(None),
            AttendanceRecord.check_out_timestamp.is_(None),
            AttendanceRecord.attendance_date >= eff_date,
            AttendanceRecord.attendance_date <= max_date,
            AttendanceRecord.attendance_classification.notin_(["ABSENT", "ON_LEAVE"]),
        )
        if employee_id:
            query = query.filter(AttendanceRecord.employee_id == employee_id)

        open_records = query.with_for_update(of=AttendanceRecord, skip_locked=True).all()
        if not open_records:
            return []

        updated: List[AttendanceRecord] = []
        for record in open_records:
            cutoff_local = datetime.combine(record.attendance_date, cutoff_t, tzinfo=tz)
            cutoff_utc = cutoff_local.astimezone(timezone.utc)
            check_in_ts = ensure_utc(record.check_in_timestamp)
            if check_in_ts is None or current_utc < cutoff_utc or check_in_ts >= cutoff_utc:
                continue

            record.check_out_timestamp = cutoff_utc
            record.recorded_working_duration = calculate_working_hours(check_in_ts, cutoff_utc)
            schedule = record.employee.schedule if record.employee else None
            record.is_early_departure = check_early_departure(cutoff_local, schedule)
            record.is_incomplete = False

            db.add(AuditLog(
                actor="SYSTEM",
                actor_role="SYSTEM",
                action="AUTO_CHECK_OUT",
                entity_type="ATTENDANCE",
                entity_id=str(record.id),
                after_values=json.dumps({
                    "employee_id": record.employee_id,
                    "attendance_date": record.attendance_date.isoformat(),
                    "check_out_timestamp": cutoff_utc.isoformat(),
                    "recorded_working_duration": record.recorded_working_duration,
                }),
                reason=f"Automatic check-out at {cutoff_local.strftime('%H:%M')} IST for unclosed check-in",
            ))
            updated.append(record)

        if updated:
            try:
                db.commit()
            except Exception:
                db.rollback()
                raise
        return updated

    @staticmethod
    def process_check_out(db: Session, employee: Employee) -> AttendanceRecord:
        AttendanceService.auto_checkout_overdue_records(db, employee_id=employee.employee_id)
        current_date, now_utc = get_current_company_date_and_time()
        tz = get_company_tz()
        local_now = datetime.now(tz)

        record = db.query(AttendanceRecord).filter(
            AttendanceRecord.employee_id == employee.employee_id,
            AttendanceRecord.attendance_date == current_date
        ).with_for_update().first()

        approved_leave = db.query(LeaveRequest).filter(
            LeaveRequest.employee_id == employee.employee_id,
            LeaveRequest.status == "APPROVED",
            LeaveRequest.start_date <= current_date,
            LeaveRequest.end_date >= current_date
        ).first()
        if approved_leave:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Your leave request has been approved for today. Check-out is not required."
            )

        if not record:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No check-in record found for today. Check-in is required before checking out."
            )

        if record.attendance_classification == "ON_LEAVE":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Your leave request has been approved for today. Check-out is not required."
            )
        if record.attendance_classification == "ABSENT":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot check out on an absent record."
            )

        if not record.check_in_timestamp:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Check-in timestamp is missing. Please contact your administrator."
            )

        # Idempotency: If already checked out, do not overwrite timestamp!
        if record.check_out_timestamp is not None:
            return record

        # Perform checkout
        record.check_out_timestamp = now_utc
        duration = calculate_working_hours(record.check_in_timestamp, now_utc)
        record.recorded_working_duration = duration
        record.is_early_departure = check_early_departure(local_now, employee.schedule)
        record.is_incomplete = False

        db.commit()
        db.refresh(record)
        return record

    @staticmethod
    def get_today_status(db: Session, employee_id: str) -> Optional[AttendanceRecord]:
        AttendanceService.auto_checkout_overdue_records(db, employee_id=employee_id)
        current_date, _ = get_current_company_date_and_time()
        return db.query(AttendanceRecord).filter(
            AttendanceRecord.employee_id == employee_id,
            AttendanceRecord.attendance_date == current_date
        ).first()

    @staticmethod
    def manual_correction(
        db: Session,
        record_id: int,
        admin_actor: str,
        user_id: int,
        classification: Optional[str],
        day_type: Optional[str],
        check_in: Optional[datetime],
        check_out: Optional[datetime],
        reason: str,
        ip: Optional[str] = None
    ) -> AttendanceRecord:
        record = db.query(AttendanceRecord).filter(AttendanceRecord.id == record_id).with_for_update().first()
        if not record:
            raise HTTPException(status_code=404, detail="Attendance record not found")

        before_state = {
            "classification": record.attendance_classification,
            "day_type": record.day_type,
            "check_in": ensure_utc(record.check_in_timestamp).isoformat() if record.check_in_timestamp else None,
            "check_out": ensure_utc(record.check_out_timestamp).isoformat() if record.check_out_timestamp else None,
            "duration": record.recorded_working_duration,
        }

        if classification:
            record.attendance_classification = classification
        if day_type:
            record.day_type = day_type
        if check_in is not None:
            record.check_in_timestamp = ensure_utc(check_in)
        if check_out is not None:
            record.check_out_timestamp = ensure_utc(check_out)

        cin_utc = ensure_utc(record.check_in_timestamp)
        cout_utc = ensure_utc(record.check_out_timestamp)
        if cin_utc and cout_utc and cout_utc <= cin_utc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Check-out time must be after check-in time."
            )

        tz = get_company_tz()
        schedule = record.schedule or (record.employee.schedule if record.employee else None)
        if cin_utc:
            record.is_late = check_lateness(cin_utc.astimezone(tz), schedule)
        if cout_utc:
            record.is_early_departure = check_early_departure(cout_utc.astimezone(tz), schedule)

        if cin_utc and cout_utc:
            record.recorded_working_duration = calculate_working_hours(cin_utc, cout_utc)
            record.is_incomplete = False
        else:
            record.is_incomplete = bool(cin_utc and not cout_utc)

        record.is_manually_corrected = True
        record.correction_reason = reason
        record.corrected_by_user_id = user_id

        after_state = {
            "classification": record.attendance_classification,
            "day_type": record.day_type,
            "check_in": ensure_utc(record.check_in_timestamp).isoformat() if record.check_in_timestamp else None,
            "check_out": ensure_utc(record.check_out_timestamp).isoformat() if record.check_out_timestamp else None,
            "duration": record.recorded_working_duration,
        }

        # Log audit trail
        audit = AuditLog(
            actor=admin_actor,
            actor_role="ADMIN",
            action="ATTENDANCE_CORRECTION",
            entity_type="ATTENDANCE_RECORD",
            entity_id=str(record.id),
            before_values=json.dumps(before_state),
            after_values=json.dumps(after_state),
            reason=reason,
            ip_address=ip
        )
        db.add(audit)
        db.commit()
        db.refresh(record)
        return record

    @staticmethod
    def add_manual_attendance(
        db: Session,
        employee_id: str,
        attendance_date: date,
        classification: str,
        day_type: str,
        check_in_time: Optional[str],
        check_out_time: Optional[str],
        reason: str,
        admin_actor: str,
        user_id: int
    ) -> AttendanceRecord:
        emp = db.query(Employee).filter(Employee.employee_id == employee_id).first()
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found")

        tz = get_company_tz()
        check_in_utc = None
        check_out_utc = None

        if check_in_time and ":" in check_in_time:
            h, m = map(int, check_in_time.split(":")[:2])
            check_in_utc = datetime(attendance_date.year, attendance_date.month, attendance_date.day, h, m, tzinfo=tz).astimezone(timezone.utc)

        if check_out_time and ":" in check_out_time:
            h, m = map(int, check_out_time.split(":")[:2])
            check_out_utc = datetime(attendance_date.year, attendance_date.month, attendance_date.day, h, m, tzinfo=tz).astimezone(timezone.utc)

        record = db.query(AttendanceRecord).filter(
            AttendanceRecord.employee_id == employee_id,
            AttendanceRecord.attendance_date == attendance_date
        ).first()

        effective_cin = check_in_utc if check_in_utc is not None else (ensure_utc(record.check_in_timestamp) if record else None)
        effective_cout = check_out_utc if check_out_utc is not None else (ensure_utc(record.check_out_timestamp) if record else None)

        if effective_cin and effective_cout and effective_cout <= effective_cin:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Check-out time must be after check-in time."
            )

        duration = calculate_working_hours(effective_cin, effective_cout) if (effective_cin and effective_cout) else 0.0
        is_late = check_lateness(effective_cin.astimezone(tz), emp.schedule) if effective_cin else False
        is_early = check_early_departure(effective_cout.astimezone(tz), emp.schedule) if effective_cout else False

        if record:
            record.attendance_classification = classification
            record.day_type = day_type
            if check_in_utc is not None:
                record.check_in_timestamp = check_in_utc
            if check_out_utc is not None:
                record.check_out_timestamp = check_out_utc
            if effective_cin and effective_cout:
                record.recorded_working_duration = duration
            record.is_late = is_late
            record.is_early_departure = is_early
            record.is_incomplete = bool(effective_cin and not effective_cout)
            record.is_manually_corrected = True
            record.correction_reason = reason
            record.corrected_by_user_id = user_id
        else:
            record = AttendanceRecord(
                employee_id=employee_id,
                attendance_date=attendance_date,
                attendance_classification=classification,
                day_type=day_type,
                check_in_timestamp=check_in_utc,
                check_out_timestamp=check_out_utc,
                recorded_working_duration=duration,
                is_late=is_late,
                is_early_departure=is_early,
                is_incomplete=bool(check_in_utc and not check_out_utc),
                is_manually_corrected=True,
                correction_reason=reason,
                corrected_by_user_id=user_id,
                schedule_id=emp.schedule.id if emp.schedule else None,
            )
            db.add(record)

        audit = AuditLog(
            actor=admin_actor,
            actor_role="ADMIN",
            action="MANUAL_ATTENDANCE_ENTRY",
            entity_type="ATTENDANCE_RECORD",
            entity_id=f"{employee_id}_{attendance_date}",
            after_values=json.dumps({
                "employee_id": employee_id,
                "date": attendance_date.isoformat(),
                "status": classification,
                "duration": duration
            }),
            reason=reason
        )
        db.add(audit)
        db.commit()
        db.refresh(record)
        return record
