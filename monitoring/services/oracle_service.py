"""
Service d'accès en lecture seule à la base Oracle OMBOOST.
Identifie les clients bloqués ayant totalement remboursé leur crédit.
"""
import logging
from contextlib import contextmanager

from django.conf import settings

logger = logging.getLogger('monitoring')

# Requête principale : clients bloqués ayant totalement remboursé
# Logique :
#   1. latest_cmd      → dernière commande BLOCK/UNBLOCK par subscriber
#   2. currently_blocked → ceux dont la dernière commande est BLOCK
#   3. repaid_by_due   → montant remboursé avant ou à la date d'échéance (pour calcul pénalité)
#   4. total_repaid    → total des remboursements (toutes dates)
#   5. loan_calc       → montant total dû avec pénalité éventuelle (10 % sur le reste si dépassé)
#   6. subscriber_loan_status → agrégation par subscriber (HAVING : remboursé >= dû)
#   Résultat final : jointure avec SUBSCRIBERS pour les coordonnées
_QUERY = """
WITH latest_cmd AS (
    SELECT
        t.SUBSCRIBER_ID,
        t.COMMAND_TYPE,
        t.CREATED_ON,
        t.AMOUNT AS TXN_AMOUNT,
        ROW_NUMBER() OVER (
            PARTITION BY t.SUBSCRIBER_ID
            ORDER BY t.CREATED_ON DESC
        ) AS rn
    FROM {schema}.TRANSACTIONS t
    WHERE t.IS_DELETED = 0
      AND t.COMMAND_TYPE IN ('BLOCK', 'UNBLOCK')
      AND t.TXN_STATUS = :success_status
),
currently_blocked AS (
    SELECT SUBSCRIBER_ID, CREATED_ON AS BLOCKED_ON, TXN_AMOUNT
    FROM latest_cmd
    WHERE rn = 1
      AND COMMAND_TYPE = 'BLOCK'
),
repaid_by_due AS (
    SELECT
        r.LOAN_ID,
        SUM(r.AMOUNT) AS AMOUNT_PAID_BY_DUE
    FROM {schema}.REPAYMENTS r
    INNER JOIN {schema}.LOANS l ON l.ID = r.LOAN_ID
    WHERE r.IS_DELETED = 0
      AND r.TXN_STATUS = :success_status
      AND r.CREATED_ON <= l.DUEDATE
    GROUP BY r.LOAN_ID
),
total_repaid_per_loan AS (
    SELECT
        r.LOAN_ID,
        SUM(r.AMOUNT) AS TOTAL_REPAID
    FROM {schema}.REPAYMENTS r
    WHERE r.IS_DELETED = 0
      AND r.TXN_STATUS = :success_status
    GROUP BY r.LOAN_ID
),
loan_calc AS (
    SELECT
        l.ID            AS LOAN_ID,
        l.SUBSCRIBER_ID,
        l.AMOUNT,
        l.SERVICE_FEE,
        l.DUEDATE,
        l.CREATED_ON    AS LOAN_CREATED_ON,
        (l.AMOUNT + l.SERVICE_FEE) AS BASE_DUE,
        NVL(rbd.AMOUNT_PAID_BY_DUE, 0) AS PAID_BY_DUE,
        NVL(trpl.TOTAL_REPAID, 0)       AS TOTAL_REPAID,
        CASE
            WHEN SYSDATE > l.DUEDATE
             AND NVL(rbd.AMOUNT_PAID_BY_DUE, 0) < (l.AMOUNT + l.SERVICE_FEE)
            THEN
                (l.AMOUNT + l.SERVICE_FEE)
                + GREATEST(0,
                    (l.AMOUNT + l.SERVICE_FEE) - NVL(rbd.AMOUNT_PAID_BY_DUE, 0)
                  ) * 0.10
            ELSE
                (l.AMOUNT + l.SERVICE_FEE)
        END AS TOTAL_DUE_WITH_PENALTY
    FROM {schema}.LOANS l
    LEFT JOIN repaid_by_due       rbd  ON rbd.LOAN_ID  = l.ID
    LEFT JOIN total_repaid_per_loan trpl ON trpl.LOAN_ID = l.ID
    WHERE l.IS_DELETED = 0
),
subscriber_loan_status AS (
    SELECT
        lc.SUBSCRIBER_ID,
        COUNT(lc.LOAN_ID)              AS TOTAL_LOANS,
        SUM(lc.BASE_DUE)               AS SUM_BASE_DUE,
        SUM(lc.TOTAL_DUE_WITH_PENALTY) AS SUM_DUE_WITH_PENALTY,
        SUM(lc.TOTAL_REPAID)           AS SUM_REPAID,
        MAX(lc.DUEDATE)                AS LATEST_DUEDATE
    FROM loan_calc lc
    INNER JOIN currently_blocked cb ON cb.SUBSCRIBER_ID = lc.SUBSCRIBER_ID
    GROUP BY lc.SUBSCRIBER_ID
    HAVING SUM(lc.TOTAL_REPAID) >= SUM(lc.TOTAL_DUE_WITH_PENALTY)
)
SELECT
    s.MSISDN,
    TRIM(NVL(s.FIRSTNAME, '') || ' ' || NVL(s.LASTNAME, '')) AS FULL_NAME,
    NVL(s.TANGO_ID, '')                                       AS TANGO_ID,
    RAWTOHEX(s.ID)                                            AS SUBSCRIBER_ID,
    sls.TOTAL_LOANS,
    sls.SUM_BASE_DUE,
    sls.SUM_DUE_WITH_PENALTY,
    sls.SUM_REPAID,
    sls.SUM_REPAID - sls.SUM_DUE_WITH_PENALTY                AS SURPLUS,
    sls.LATEST_DUEDATE,
    cb.BLOCKED_ON,
    ROUND(CAST(SYSDATE AS DATE) - CAST(cb.BLOCKED_ON AS DATE)) AS DAYS_BLOCKED
FROM subscriber_loan_status sls
INNER JOIN currently_blocked cb ON cb.SUBSCRIBER_ID = sls.SUBSCRIBER_ID
INNER JOIN {schema}.SUBSCRIBERS s ON s.ID = sls.SUBSCRIBER_ID
WHERE s.IS_DELETED = 0
ORDER BY cb.BLOCKED_ON ASC
"""


@contextmanager
def _get_connection():
    """Crée une connexion Oracle en mode thin (sans Oracle Client)."""
    import oracledb  # import différé pour éviter les conflits au démarrage
    conn = None
    try:
        conn = oracledb.connect(
            user=settings.ORACLE_USER,
            password=settings.ORACLE_PASSWORD,
            dsn=settings.ORACLE_DSN,
        )
        yield conn
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass


def extract_blocked_repaid_clients():
    """
    Retourne la liste des clients bloqués ayant totalement remboursé.
    Chaque élément est un dict avec les clés :
        msisdn, full_name, tango_id, subscriber_id,
        total_loans, sum_base_due, sum_due_with_penalty,
        sum_repaid, surplus, latest_duedate, blocked_on, days_blocked
    Lève une exception en cas d'erreur Oracle.
    """
    schema = settings.ORACLE_SCHEMA
    success_status = settings.ORACLE_SUCCESS_STATUS
    sql = _QUERY.format(schema=schema)

    logger.info("Connexion Oracle — début extraction")
    with _get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(sql, success_status=success_status)
            columns = [col[0].lower() for col in cursor.description]
            rows = cursor.fetchall()

    clients = [dict(zip(columns, row)) for row in rows]
    logger.info("Extraction terminée — %d client(s) trouvé(s)", len(clients))
    return clients


def test_oracle_connection():
    """Teste la connexion Oracle. Retourne (True, None) ou (False, message_erreur)."""
    try:
        with _get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1 FROM DUAL")
                cursor.fetchone()
        return True, None
    except Exception as exc:
        return False, str(exc)
