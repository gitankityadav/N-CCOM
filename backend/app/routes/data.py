
from fastapi import APIRouter, HTTPException, Query, Request
from psycopg import sql
from psycopg.rows import dict_row

from app.database import get_db_pool
from app.auth import get_actor, get_iot_patient, patient_simulator_enabled
from app.permissions import readable_tables, require_read

router = APIRouter(prefix="/api", tags=["Data"])

TABLES = [
    "hospitals",
    "patients",
    "nurses",
    "medical_devices",
    "logistics_shipments",
    "resilience_alerts",
    "distribution_centers",
    "suppliers",
    "inventory",
    "therapy_episodes",
    "therapy_sessions",
    "nurse_patient_assignment",
    "device_patient_assignment",
    "patient_supply_plan",
    "shipment_patient_allocation",
    "shipment_events",
    "technician_master",
    "device_alarms",
    "service_tickets",
    "work_orders",
    "intervention_cases",
    "recall_cases",
    "firmware_campaigns",
    "firmware_execution",
    "audit_log",
    "ticket_status_history",
    "risk_register",
]


@router.get("/tables")
def get_tables(request: Request):
    """Tables the signed-in role may read; the UI loads exactly this list."""
    return {"tables": readable_tables(get_actor(request), TABLES)}


@router.get("/summary")
def get_summary(request: Request):
    tables = readable_tables(get_actor(request), TABLES)
    pool = get_db_pool()

    try:
        counts = {}

        with pool.connection() as connection:
            with connection.cursor(row_factory=dict_row) as cursor:
                for table in tables:
                    cursor.execute(
                        sql.SQL("SELECT COUNT(*) AS count FROM {}").format(sql.Identifier(table))
                    )
                    result = cursor.fetchone()
                    counts[table] = int(result["count"])

        return {
            "counts": counts,
            "total": sum(counts.values()),
        }

    except Exception:
        raise HTTPException(
            status_code=500,
            detail={"error": "Unable to load summary"},
        )


@router.get("/data/{table}")
def get_table_data(
    table: str,
    request: Request,
    iot_token: str | None = None,
    limit: int = Query(default=100, ge=1, le=50000),
    offset: int = Query(default=0, ge=0),
):
    if table not in TABLES:
        raise HTTPException(
            status_code=404,
            detail={"error": "Unknown table"},
        )

    iot_patient_id = get_iot_patient(iot_token, allow_simulator=patient_simulator_enabled()) if iot_token else None
    if iot_patient_id and table not in {"intervention_cases", "risk_register"}:
        raise HTTPException(status_code=403, detail={"error": "Patient QR links cannot access this dataset"})
    actor = get_actor(request) if not iot_patient_id else {}
    role = actor.get("role")
    nurse_id = actor.get("nurseId")
    if not iot_patient_id:
        # Every signed-in role is limited to its policy tables (deny by default).
        require_read(actor, table, TABLES)

    pool = get_db_pool()

    try:
        with pool.connection() as connection:
            with connection.cursor(row_factory=dict_row) as cursor:

                # Find the table's primary-key columns.
                cursor.execute(
                    """
                    SELECT a.attname
                    FROM pg_index i
                    JOIN pg_class t
                        ON t.oid = i.indrelid
                    JOIN pg_namespace n
                        ON n.oid = t.relnamespace
                    JOIN LATERAL
                        unnest(i.indkey) WITH ORDINALITY
                        AS k(attnum, ord)
                        ON TRUE
                    JOIN pg_attribute a
                        ON a.attrelid = t.oid
                        AND a.attnum = k.attnum
                    WHERE i.indisprimary
                      AND n.nspname = 'public'
                      AND t.relname = %s
                    ORDER BY k.ord
                    """,
                    (table,),
                )

                primary_keys = [
                    row["attname"] for row in cursor.fetchall()
                ]

                if iot_patient_id:
                    cursor.execute(sql.SQL("SELECT * FROM {} WHERE patient_id=%s ORDER BY 1 LIMIT %s OFFSET %s").format(sql.Identifier(table)), (iot_patient_id, limit, offset))
                    return {"table": table, "limit": limit, "offset": offset, "order_by": primary_keys, "rows": cursor.fetchall()}

                if role == "Nurse" and table == "nurses":
                    # The leave workflow needs a minimal cover selector. Do not
                    # expose workforce load, specialty, facility, or other fields.
                    cursor.execute("SELECT nurse_id, full_name, employment_status FROM nurses WHERE employment_status ILIKE 'active%%' OR nurse_id = %s ORDER BY full_name", (nurse_id,))
                    rows = cursor.fetchall()
                    return {"table": table, "limit": limit, "offset": offset, "order_by": primary_keys, "rows": rows}

                # Scope every patient-linked read to active assignments owned by
                # the signed-in nurse. Head Nurse tokens retain network visibility.
                if role == "Nurse" and table == "patients":
                    cursor.execute("""SELECT p.* FROM patients p
                        WHERE p.assigned_nurse_id = %s OR EXISTS (
                            SELECT 1 FROM nurse_patient_assignment a
                            WHERE a.patient_id = p.patient_id AND a.nurse_id = %s AND a.active_status = TRUE)
                        ORDER BY p.patient_id LIMIT %s OFFSET %s""", (nurse_id, nurse_id, limit, offset))
                    return {"table": table, "limit": limit, "offset": offset, "order_by": primary_keys, "rows": cursor.fetchall()}

                if role == "Nurse":
                    cursor.execute("SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name=%s AND column_name='patient_id'", (table,))
                    if cursor.fetchone():
                        query = sql.SQL("SELECT t.* FROM {} t WHERE EXISTS (SELECT 1 FROM nurse_patient_assignment a WHERE a.patient_id=t.patient_id AND a.nurse_id=%s AND a.active_status=TRUE)").format(sql.Identifier(table))
                        cursor.execute(query, (nurse_id,))
                        scoped_rows = cursor.fetchall()
                        return {"table": table, "limit": limit, "offset": offset, "order_by": primary_keys, "rows": scoped_rows[offset:offset + limit]}

                # Apply stable ordering when a primary key exists.
                if primary_keys:
                    order_clause = sql.SQL(", ").join(
                        sql.Identifier(column)
                        for column in primary_keys
                    )

                    query = sql.SQL(
                        'SELECT * FROM {}.{} ORDER BY {} '
                        'LIMIT %s OFFSET %s'
                    ).format(
                        sql.Identifier("public"),
                        sql.Identifier(table),
                        order_clause,
                    )

                    cursor.execute(query, (limit, offset))

                else:
                    # Fallback for a table without a primary key.
                    cursor.execute(
                        sql.SQL(
                            'SELECT * FROM {}.{} LIMIT %s OFFSET %s'
                        ).format(
                            sql.Identifier("public"),
                            sql.Identifier(table),
                        ),
                        (limit, offset),
                    )

                rows = cursor.fetchall()

        return {
            "table": table,
            "limit": limit,
            "offset": offset,
            "order_by": primary_keys,
            "rows": rows,
        }

    except Exception:
        raise HTTPException(
            status_code=500,
            detail={"error": "Query failed"},
        )
