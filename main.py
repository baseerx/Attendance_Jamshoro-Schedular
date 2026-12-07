from fastapi import FastAPI, Request,Depends
from zk import ZK
from dotenv import load_dotenv
import os
import logging
from fastapi.responses import JSONResponse
from database import Base
from sqlalchemy import column, Integer, String,text
from database import SessionLocal
from sqlalchemy.orm import Session
from datetime import datetime,time
import socket
# --- Load Environment Variables ---
load_dotenv()
ip = os.getenv("BIOMETRIC_IP")

port = os.getenv("BIOMETRIC_PORT")



load_dotenv()

# --- Logging Configuration ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
    handlers=[
        logging.FileHandler("app.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

app = FastAPI()


@app.get("/")
def read_root():
    logger.info("Health check: IP and port read")
    return {"ip": ip, "port": port}



    """
    for fetching all registered users finger prints we use the following get_templates method
    fingerprints = conn.get_templates()
    
    conn.set_user(uid=1, name='John Doe', privilege=0, password='1234', user_id='12014')

    conn.delete_user(uid=1)

    conn.restart()

    
    conn.poweroff()
conn.enable_device()
conn.disable_device()


conn.clear_attendance()
conn.clear_users()

-> get device information
print(conn.get_device_name())
print(conn.get_firmware_version())
print(conn.get_platform())
print(conn.get_serialnumber())

    """


@app.get("/clear_old_attendance")
def clear_old_attendance():
    try:
        zk1 = ZK(ip, port=int(port), timeout=5)
     
        conn1 = zk1.connect()
       

        conn1.disable_device()
        

        # Optional: Add logic to verify data is already backed up
        # If verified, then clear all attendance
        conn1.clear_attendance()
    

        logger.info("Cleared all attendance records from device.")
        return {"message": "Attendance records cleared from both devices."}
    except Exception as e:
        logger.error("Error clearing attendance from device", exc_info=True)
        return {"error": str(e)}
    finally:
        if conn1:
            conn1.enable_device()
            conn1.disconnect()
   
        logger.info("Disconnected from devices")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
        
@app.get("/users")
def get_users_db(db: Session = Depends(get_db)):
    sql = text("SELECT user_id, name FROM users")
    result = db.execute(sql)
    users = []
    for row in result:
        users.append({"user_id": row.user_id, "name": row.name})
    return users

@app.get("/update_jamshoro_records")
def update_jamshoro_records(db: Session = Depends(get_db)):
    conn = None

    try:
        logger.info("=" * 80)
        logger.info("Connecting to biometric device...")
        logger.info(f"IP: {ip}:{port}")

        zk = ZK(ip, port=int(port), timeout=10)

        conn = zk.connect()
        conn.disable_device()

        logger.info("Successfully connected to device.")

        # Read all users from device
        users = conn.get_users()

        logger.info(f"Total users found on device: {len(users)}")

        updated = 0
        skipped = 0
        failed = 0

        for device_user in users:

            try:
                old_user_id = str(device_user.user_id).strip()

                logger.info(
                    f"Processing UID={device_user.uid}, "
                    f"Current UserID={old_user_id}, "
                    f"Name={device_user.name}"
                )

                # Find corresponding HRIS ID
                query = text("""
                    SELECT hris_id
                    FROM employees
                    WHERE erp_id = :erp_id
                """)

                employee = db.execute(
                    query,
                    {"erp_id": old_user_id}
                ).fetchone()

                if employee is None:
                    logger.warning(
                        f"No HRIS mapping found for ERP ID {old_user_id}"
                    )
                    skipped += 1
                    continue

                new_user_id = str(employee.hris_id)

                if old_user_id == new_user_id:
                    logger.info(
                        f"Already updated. UserID={old_user_id}"
                    )
                    skipped += 1
                    continue

                logger.info(
                    f"Updating UID={device_user.uid}: "
                    f"{old_user_id} -> {new_user_id}"
                )

                conn.set_user(
                    uid=device_user.uid,
                    name=device_user.name,
                    privilege=device_user.privilege,
                    password=device_user.password,
                    group_id=device_user.group_id,
                    user_id=new_user_id
                )

                updated += 1

                logger.info(
                    f"SUCCESS: UID={device_user.uid} updated to {new_user_id}"
                )

            except Exception as ex:
                failed += 1
                logger.exception(
                    f"Failed updating UID={device_user.uid}: {ex}"
                )

        logger.info("=" * 80)
        logger.info(f"Updated : {updated}")
        logger.info(f"Skipped : {skipped}")
        logger.info(f"Failed  : {failed}")
        logger.info("=" * 80)

        return {
            "status": "completed",
            "updated": updated,
            "skipped": skipped,
            "failed": failed
        }

    except Exception as e:
        logger.exception("Error while updating biometric users.")
        return {"error": str(e)}

    finally:
        if conn:
            try:
                conn.enable_device()
                conn.disconnect()
                logger.info("Disconnected from biometric device.")
            except Exception as ex:
                logger.warning(f"Error while disconnecting: {ex}")

@app.get("/get_attendance")
def get_employees_attendance():
    conn = None
    try:
        # logger.info("Connecting to device to fetch attendance...")
        first_machine=call_biometric_machines(ip, port)
        
        return {"first_machine_attendance": first_machine["attendance"]}
    except Exception as e:
        logger.error("Error while fetching attendance", exc_info=True)
        return {"error": str(e)}
    finally:
        if conn:
            conn.enable_device()
            conn.disconnect()
            logger.info("Disconnected from device")

def check_device_connection(ip, port):
    conn = None
    try:
        # Step 1: Check network connectivity (IP + PORT)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(3)
        result = sock.connect_ex((ip, int(port)))
        sock.close()

        if result != 0:
            return {"ip": ip, "status": "NOT REACHABLE", "zk_connected": False}

        # Step 2: Try ZK device connection
        zk = ZK(ip, port=int(port), timeout=5)
        conn = zk.connect()
        conn.disable_device()

        return {"ip": ip, "status": "CONNECTED", "zk_connected": True}

    except Exception as e:
        return {"ip": ip, "status": "ERROR", "zk_connected": False, "error": str(e)}

    finally:
        if conn:
            conn.enable_device()
            conn.disconnect()

@staticmethod
def call_biometric_machines(ip,port):
    conn = None
    try:
        # logger.info("Connecting to device to fetch attendance...")
        zk = ZK(ip, port=int(port), timeout=5)
        conn = zk.connect()
        conn.disable_device()
        attendance = conn.get_attendance()
        store_in_db(attendance)
        logger.info("Attendance records fetched successfully")
        return {"attendance": attendance}
    except Exception as e:
        logger.error("Error while fetching attendance", exc_info=True)
        return {"error": str(e)}
    finally:
        if conn:
            conn.enable_device()
            conn.disconnect()
            logger.info("Disconnected from device")

@app.get("/delete_user/{uid}")
def delete_user(uid: int):
    conn = None

    try:
        logger.info("=" * 60)
        logger.info(f"Connecting to biometric device to delete UID={uid}")

        zk = ZK(ip, port=int(port), timeout=10)

        conn = zk.connect()
        conn.disable_device()

        logger.info("Connected successfully.")

        # Verify the user exists
        users = conn.get_users()

        user = next((u for u in users if u.uid == uid), None)

        if user is None:
            logger.warning(f"User with UID={uid} not found.")

            return {
                "success": False,
                "message": f"User with UID {uid} not found."
            }

        logger.info(
            f"Deleting user: UID={user.uid}, "
            f"UserID={user.user_id}, "
            f"Name={user.name}"
        )

        conn.delete_user(uid=uid)

        logger.info(f"User UID={uid} deleted successfully.")

        return {
            "success": True,
            "message": "User deleted successfully.",
            "deleted_user": {
                "uid": user.uid,
                "user_id": user.user_id,
                "name": user.name
            }
        }

    except Exception as e:
        logger.exception("Error deleting user.")
        return {
            "success": False,
            "error": str(e)
        }

    finally:
        if conn:
            try:
                conn.enable_device()
                conn.disconnect()
                logger.info("Disconnected from biometric device.")
            except Exception as ex:
                logger.warning(f"Disconnect error: {ex}")

@staticmethod
def call_biometric_machines_for_attendance(ip,port):
    conn = None
    try:
        # logger.info("Connecting to device to fetch attendance...")
        zk = ZK(ip, port=int(port), timeout=5)
        conn = zk.connect()
        conn.disable_device()
        attendance = conn.get_attendance()
        # store_in_db(attendance)
        logger.info("Attendance records fetched successfully")
        return {"attendance": attendance}
    except Exception as e:
        logger.error("Error while fetching attendance", exc_info=True)
        return {"error": str(e)}
    finally:
        if conn:
            conn.enable_device()
            conn.disconnect()
            logger.info("Disconnected from device")

# Dependency to get DB session

def store_in_db(attendance):
    db: Session = SessionLocal()
    try:
        for record in attendance:
            new_record = vars(record)
            timestamp_dt = new_record["timestamp"]
            if isinstance(timestamp_dt, str):
                timestamp_dt = datetime.strptime(timestamp_dt, "%Y-%m-%d %H:%M:%S")

            # Check for duplicate record (exact timestamp)
            check_sql = text("""
                SELECT TOP 1 1 FROM attendance 
                WHERE user_id = :user_id AND timestamp = :timestamp
            """)
            result = db.execute(check_sql, {
                "user_id": new_record["user_id"],
                "timestamp": timestamp_dt,
            }).first()

            if result:
                logger.info(f"Duplicate entry skipped for user {new_record['user_id']} at {timestamp_dt}")
                continue

            # Get existing records for the user on the same day
            check_today_sql = text("""
                SELECT COUNT(*) as count, MIN(timestamp) as first_timestamp, 
                       MAX(timestamp) as last_timestamp,
                       (SELECT TOP 1 status FROM attendance 
                        WHERE user_id = :user_id AND CAST(timestamp AS DATE) = :date_only 
                        ORDER BY timestamp DESC) as status
                FROM attendance
                WHERE user_id = :user_id AND CAST(timestamp AS DATE) = :date_only
            """)
            date_only = timestamp_dt.date().isoformat()
            result = db.execute(check_today_sql, {
                "user_id": new_record["user_id"],
                "date_only": date_only,
            }).first()

            count_today = result[0] if result else 0
            first_timestamp = result[1] if result and result[1] else None
            last_timestamp = result[2] if result and result[2] else None
            current_status = result[3] if result and result[3] else None

            # Define time thresholds
            check_out_time = datetime.combine(timestamp_dt.date(), time(16, 0))
            check_out_after_twelve = datetime.combine(timestamp_dt.date(), time(12, 0))

            # Determine status based on timestamp and existing records
            if timestamp_dt < check_out_after_twelve:
                if count_today == 0:
                    status = 'Checked In'
                else:
                    logger.info(f"Ignoring new entry before 12 PM for user {new_record['user_id']} at {timestamp_dt}")
                    continue
            else:
                if count_today == 0:
                    status = 'Checked In'
                else:
                    if current_status in ['Early Checked Out', 'Checked Out'] and last_timestamp >= check_out_after_twelve:
                        status = 'Checked Out' if timestamp_dt >= check_out_time else 'Early Checked Out'
                        delete_sql = text("""
                            DELETE FROM attendance
                            WHERE user_id = :user_id AND CAST(timestamp AS DATE) = :date_only
                            AND timestamp >= :check_out_after_twelve
                        """)
                        db.execute(delete_sql, {
                            "user_id": new_record["user_id"],
                            "date_only": date_only,
                            "check_out_after_twelve": check_out_after_twelve,
                        })
                    else:
                        status = 'Checked Out' if timestamp_dt >= check_out_time else 'Early Checked Out'

            # Insert the new record
            insert_sql = text("""
                INSERT INTO attendance (uid, user_id, timestamp, status, punch, lateintime)
                VALUES (:uid, :user_id, :timestamp, :status, :punch, :lateintime)
            """)
            db.execute(insert_sql, {
                "uid": new_record["uid"],
                "user_id": new_record["user_id"],
                "timestamp": timestamp_dt,
                "status": status,
                "punch": new_record["punch"],
                # Late = after 08:30:59 from 2 Dec 2026 (after 08:30:00 before it); same rule as
                # Ismo-Dashboard backend/attendance/rules.py.
                "lateintime": 'late' if count_today == 0 and timestamp_dt.time() > (
                    time(8, 30, 59) if timestamp_dt.date() >= datetime(2026, 12, 2).date() else time(8, 30)
                ) else 'on time'
            })

        db.commit()
        logger.info("Attendance records stored in database successfully")
    except Exception as e:
        db.rollback()
        logger.error("Error while storing attendance in database", exc_info=True)
    finally:
        db.close()


@app.get("/get_users")
def get_users():
    conn = None
    try:
        logger.info("Connecting to device to fetch users...")
        zk = ZK(ip, port=int(port), timeout=5)
        conn = zk.connect()
        conn.disable_device()
        users = conn.get_users()
        logger.info("User records fetched successfully")
        return {"users": users}
    except Exception as e:
        logger.error("Error while fetching users", exc_info=True)
        return {"error": str(e)}
    finally:
        if conn:
            conn.enable_device()
            conn.disconnect()
            logger.info("Disconnected from device")


@app.get("/check_devices")
def check_all_devices():
    devices = [
        check_device_connection(ip, port),
       
    ]

    return {"devices": devices}


@app.get("/update_kapil_userid")
def update_kapil_userid():
    conn = None

    try:
        zk = ZK(ip, port=int(port), timeout=10)
        conn = zk.connect()
        conn.disable_device()

        logger.info("Updating UserID for UID=15")

        conn.set_user(
            uid=15,
            name="Kapil Dev Maheshwari",
            privilege=0,
            password="",
            group_id="",
            user_id="511"
        )

        logger.info("Successfully updated UserID from 15630 to 511")

        return {
            "success": True,
            "message": "User updated successfully.",
            "uid": 15,
            "old_user_id": "15630",
            "new_user_id": "511"
        }

    except Exception as e:
        logger.exception("Failed to update user.")
        return {"success": False, "error": str(e)}

    finally:
        if conn:
            conn.enable_device()
            conn.disconnect()

@app.get("/update_user_ids")
def update_user_ids():
    conn = None

    try:
        zk = ZK(ip, port=int(port), timeout=10)
        conn = zk.connect()
        conn.disable_device()

        updates = [
            {
                "uid": 17,
                "name": "Asghar Ali Arisar",
                "privilege": 0,
                "password": "",
                "group_id": "",
                "old_user_id": "840",
                "new_user_id": "598"
            },
            {
                "uid": 39,
                "name": "Tarique Ahmed",
                "privilege": 0,
                "password": "",
                "group_id": "",
                "old_user_id": "11582",
                "new_user_id": "10667"
            }
        ]

        for user in updates:
            logger.info(
                f"Updating UID={user['uid']} "
                f"UserID {user['old_user_id']} -> {user['new_user_id']}"
            )

            conn.set_user(
                uid=user["uid"],
                name=user["name"],
                privilege=user["privilege"],
                password=user["password"],
                group_id=user["group_id"],
                user_id=user["new_user_id"]
            )

            logger.info(f"Successfully updated UID={user['uid']}")

        return {
            "success": True,
            "message": "Both user IDs updated successfully.",
            "updated_users": [
                {"uid": 17, "old_user_id": "840", "new_user_id": "598"},
                {"uid": 39, "old_user_id": "11582", "new_user_id": "10667"}
            ]
        }

    except Exception as e:
        logger.exception("Error updating user IDs.")
        return {"success": False, "error": str(e)}

    finally:
        if conn:
            conn.enable_device()
            conn.disconnect()


@app.get("/make_saddam_admin")
def make_saddam_admin():
    conn = None

    try:
        zk = ZK(ip, port=int(port), timeout=10)
        conn = zk.connect()
        conn.disable_device()

        logger.info("Granting Super Admin rights to Saddam Hussain (UID=3)")

        conn.set_user(
            uid=3,
            name="Saddam Hussain",
            privilege=14,
            password="",
            group_id="",
            user_id="10278"
        )

        logger.info("Super Admin rights granted successfully.")

        return {
            "success": True,
            "message": "Saddam Hussain is now a Super Administrator."
        }

    except Exception as e:
        logger.exception("Failed to update user privilege.")
        return {
            "success": False,
            "error": str(e)
        }

    finally:
        if conn:
            conn.enable_device()
            conn.disconnect()

@app.get("/restore_deleted_users")
def restore_deleted_users():
    conn = None

    try:
        logger.info("Connecting to biometric device...")

        zk = ZK(ip, port=int(port), timeout=10)
        conn = zk.connect()
        conn.disable_device()

        users = [
            {
                "uid": 1,
                "user_id": "2",
                "name": "Zameer Shah",
                "privilege": 14,   # Super Admin
                "password": "",
                "group_id": ""
            },
            {
                "uid": 2,
                "user_id": "428",
                "name": "Saddam Hussain",
                "privilege": 14,   # Super Admin
                "password": "",
                "group_id": ""
            }
        ]

        restored = []

        for user in users:
            logger.info(
                f"Restoring UID={user['uid']}, "
                f"UserID={user['user_id']}, "
                f"Name={user['name']}"
            )

            conn.set_user(
                uid=user["uid"],
                name=user["name"],
                privilege=user["privilege"],
                password=user["password"],
                group_id=user["group_id"],
                user_id=user["user_id"]
            )

            restored.append(user)

        logger.info("Users restored successfully.")

        return {
            "success": True,
            "message": "Users restored successfully.",
            "users": restored
        }

    except Exception as e:
        logger.exception("Error restoring users.")
        return {
            "success": False,
            "error": str(e)
        }

    finally:
        if conn:
            conn.enable_device()
            conn.disconnect()
            logger.info("Disconnected from biometric device.")

def get_device_ips():
    """Device IPs configured in .env. BIOMETRIC_IP may hold a comma separated list."""
    return [x.strip() for x in (ip or "").split(",") if x.strip()]


@app.get("/jamshoro_unregistered_report")
def jamshoro_unregistered_report(db: Session = Depends(get_db)):
    """
    Employees posted at ISMO-Jamshoro in the employees table who are NOT
    enrolled on any biometric device listed in the .env file.

    A device user is matched to an employee by hris_id first, then by erp_id
    (devices not yet migrated by /update_jamshoro_records still carry erp_id).
    """
    device_ips = get_device_ips()

    if not device_ips:
        logger.error("BIOMETRIC_IP is not set in .env")
        return JSONResponse(
            status_code=500,
            content={"error": "BIOMETRIC_IP is not configured in .env"}
        )

    logger.info("=" * 80)
    logger.info(f"Building Jamshoro unregistered report for devices: {device_ips}")

    # --- 1. Collect every user_id enrolled on the configured devices ---
    enrolled = {}          # user_id -> [{ip, uid, name}]
    device_status = []

    for device_ip in device_ips:
        conn = None
        try:
            zk = ZK(device_ip, port=int(port), timeout=10)
            conn = zk.connect()
            conn.disable_device()

            users = conn.get_users()

            for device_user in users:
                key = str(device_user.user_id).strip()
                enrolled.setdefault(key, []).append({
                    "ip": device_ip,
                    "uid": device_user.uid,
                    "name": device_user.name
                })

            device_status.append({
                "ip": device_ip,
                "status": "CONNECTED",
                "users_found": len(users)
            })
            logger.info(f"{device_ip}: {len(users)} users read from device")

        except Exception as e:
            device_status.append({
                "ip": device_ip,
                "status": "ERROR",
                "error": str(e)
            })
            logger.exception(f"Could not read users from {device_ip}")

        finally:
            if conn:
                try:
                    conn.enable_device()
                    conn.disconnect()
                except Exception as ex:
                    logger.warning(f"Error while disconnecting {device_ip}: {ex}")

    # A device that failed would make every employee look unregistered.
    if any(d["status"] != "CONNECTED" for d in device_status):
        logger.error("Aborting report: at least one device could not be read.")
        return JSONResponse(
            status_code=503,
            content={
                "error": "One or more devices could not be read; "
                         "report aborted to avoid false 'not registered' results.",
                "devices": device_status
            }
        )

    # --- 2. Jamshoro employees from the database ---
    query = text("""
        SELECT e.hris_id,
               e.erp_id,
               e.name,
               e.cnic,
               e.position,
               e.flag,
               s.name  AS section,
               d.title AS designation,
               g.name  AS grade
        FROM employees e
        JOIN locations l         ON l.id = e.location_id
        LEFT JOIN sections s     ON s.id = e.section_id
        LEFT JOIN designations d ON d.id = e.designation_id
        LEFT JOIN grades g       ON g.id = e.grade_id
        WHERE l.name LIKE '%Jamshoro%'
        ORDER BY e.name
    """)

    employees = db.execute(query).fetchall()

    # --- 3. Split into registered / not registered ---
    not_registered = []
    registered_count = 0

    for emp in employees:
        hris_id = str(emp.hris_id).strip()
        erp_id = str(emp.erp_id).strip()

        if hris_id in enrolled or erp_id in enrolled:
            registered_count += 1
            continue

        not_registered.append({
            "hris_id": emp.hris_id,
            "erp_id": emp.erp_id,
            "name": emp.name,
            "cnic": emp.cnic,
            "designation": emp.designation,
            "section": emp.section,
            "grade": emp.grade,
            "position": emp.position,
            "active": emp.flag == 1
        })

        logger.warning(
            f"NOT ENROLLED: HRIS={emp.hris_id} ERP={emp.erp_id} {emp.name}"
        )

    # --- 4. Device users that map to no Jamshoro employee ---
    jamshoro_ids = {str(e.hris_id).strip() for e in employees}
    jamshoro_ids |= {str(e.erp_id).strip() for e in employees}

    unmapped_device_users = []

    for user_id, entries in enrolled.items():
        if user_id in jamshoro_ids:
            continue

        # The ID may still belong to an employee posted at another location.
        owner = db.execute(
            text("""
                SELECT e.name, l.name AS location
                FROM employees e
                JOIN locations l ON l.id = e.location_id
                WHERE e.hris_id = :uid OR e.erp_id = :uid
            """),
            {"uid": user_id}
        ).fetchone()

        for entry in entries:
            unmapped_device_users.append({
                "device_ip": entry["ip"],
                "uid": entry["uid"],
                "user_id": user_id,
                "device_name": entry["name"],
                "belongs_to": owner.name if owner else None,
                "belongs_to_location": owner.location if owner else None
            })

    logger.info(
        f"Jamshoro employees={len(employees)} "
        f"registered={registered_count} "
        f"not_registered={len(not_registered)}"
    )
    logger.info("=" * 80)

    return {
        "location": "ISMO-Jamshoro",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "devices": device_status,
        "summary": {
            "employees_in_db": len(employees),
            "registered_on_device": registered_count,
            "not_registered": len(not_registered),
            "device_users_not_mapped": len(unmapped_device_users)
        },
        "not_registered": not_registered,
        "device_users_not_mapped": unmapped_device_users
    }
