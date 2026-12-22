"""Who may read what. Everything is deny-by-default and enforced in code, never by the model.

NOTE: the table/column lists below are a proposal until the business signs them off.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

ADMIN_ROLES = {"SUPERADMIN", "ADMIN", "COMPANY"}
ORG_OWNER_ROLES = {"SUPERADMIN", "COMPANY"}  # the organization's owner level; ADMIN is a company admin; everything else is a user

# Never readable by anyone through the chatbot: credentials, tokens, platform/billing/partner internals,
# connector agents (hold secrets), media/upload bookkeeping.
BLOCKED_TABLE_RE = re.compile(
    r"^(Tenant|Organization.*|Org[A-Z].*|UserIdentity|PlatformAdmin.*|Platform.*|PasswordResetToken|"
    r"EmailVerificationToken|EmailChangeToken|RefreshToken|OrgRefreshToken|Partner.*|SubscriptionPlan|"
    r"TenantSubscription|TenantServicePeriod|SubscriptionPayment|MonthlyInvoice|InvoicePayment|"
    r"UsageLog|AwsCostLedger|TenantUsage.*|DiscountCoupon|CouponAssignment|WAPlatformConfig|WARateCard|"
    r"WAPricingRate|WAMetaDailyCost|WAWebhookLog|TallyAgent|TallyAgentTask|BiometricAgent|BiometricAgentTask|"
    r"TallyConnection|BiometricConnection|BiometricConnectionShare|TallyWriteRequest|TallyWriteAudit|TallyWriteSetting|"
    r"UploadSession|Media|WAMedia|WebsiteSettings|SalesMessage|Quotation|BrochureSend|ProformaInvoice|"
    r"ReleaseNote.*|SignupRequest|OrganizationConversionRequest|Implementation.*|TenantFeatureAccess|"
    r"UserPermission|ProfileSidebarMenu|TallySource.*|SfmsPoTemplate)$"
)

# Sensitive for normal (non-admin) users: salary/payroll/loans, accounting, bank, audit.
USER_BLOCKED_TABLE_RE = re.compile(
    r"^(Payslip|SalaryStructure|EmployeeSalaryStructure|HrSalary.*|HrPayroll.*|PayrollRun|PayPolicy|HrEmployeeLoan|"
    r"HrLoanDeduction|HrAdvanceRequest|HrExpenseAllowance|HrIncrementCondition|FinancialBudget|FinancialModuleAllocation|"
    r"CompanyBankAccount|CompanyBillingAddress|AuditLog|PaymentWorkflow.*|SFMSPayment|SFMSFreightPayment|"
    r"DSBankGuarantee.*|DSLoan|Tally.*|PcExpense|PcPettyCash|PcPettyCashBalance|WA.*)$"
)

# Columns that are never returned (secrets/credentials) for anyone.
BLOCKED_COLUMN_RE = re.compile(r"(password|passwd|secret|token|apikey|api_key|otp|hash|privatekey|credential|webhookurl|refresh)", re.I)

# Extra personal/financial identity columns hidden from non-admin users.
USER_BLOCKED_COLUMN_RE = re.compile(r"(aadhaar|aadhar|pannumber|panno|bankaccount|accountnumber|ifsc|salary|ctc|gross|netpay|wage|checkinphoto|checkoutphoto|selfie)", re.I)

# Only these table-valued functions may appear in FROM.
ALLOWED_TABLE_FUNCS = {"generate_series"}

BLOCKED_FUNC_PREFIXES = ("pg_", "lo_", "dblink", "xpath", "query_to_", "txid_", "ts_debug", "brin_", "gin_", "pgp_")
BLOCKED_FUNCS = {
    "set_config", "current_setting", "version", "current_version", "current_user", "session_user", "current_database", "current_schema",
    "current_schemas", "inet_server_addr", "inet_server_port", "inet_client_addr", "inet_client_port",
    "pg_sleep", "sleep", "nextval", "setval", "currval", "lastval", "copy", "dblink", "format_type", "has_table_privilege",
    "current_role", "user", "current_catalog", "database", "schema", "repeat", "current_query", "to_regclass", "pg_ls_dir", "pg_read_file", "pg_stat_file", "lo_import", "lo_export",
}


# Functions sqlglot does NOT know by name (parsed as "anonymous") are denied unless listed here. This is an
# allowlist on purpose: Postgres has many functions that take a table name or SQL text as a STRING
# (table_to_xml, ts_rewrite, query_to_xml, ...) and would bypass the tenant scoping. Known-typed functions
# (count, sum, coalesce, date_trunc, ...) are handled by sqlglot itself and only the denylist above applies.
ALLOWED_ANON_FUNCS = {
    "abs", "age", "array_length", "array_to_string", "bool_and", "bool_or", "btrim", "cardinality", "ceil", "ceiling",
    "char_length", "character_length", "concat", "concat_ws", "cume_dist", "date_bin", "date_part", "date_trunc",
    "dense_rank", "div", "every", "exp", "first_value", "floor", "generate_series", "greatest", "initcap", "isfinite",
    "json_array_length", "json_build_array", "json_build_object", "json_typeof", "jsonb_array_length",
    "jsonb_build_array", "jsonb_build_object", "jsonb_typeof", "lag", "last_value", "lead", "least", "left", "length",
    "ln", "log", "lower", "ltrim", "make_date", "make_interval", "make_timestamp", "md5_disabled", "mod", "mode",
    "nth_value", "ntile", "nullif", "percent_rank", "percentile_cont", "percentile_disc", "position", "power",
    "rank", "regexp_replace", "right", "round", "row_number", "rtrim", "sign", "split_part", "sqrt", "stddev",
    "stddev_pop", "stddev_samp", "string_agg", "string_to_array", "strpos", "substr", "substring", "timezone",
    "to_char", "to_date", "to_number", "to_timestamp", "translate", "trim", "trunc", "upper", "variance",
    "var_pop", "var_samp", "width_bucket", "jsonb_agg", "json_agg", "jsonb_object_agg", "array_agg", "unnest",
    "coalesce", "extract", "now", "statement_timestamp_disabled", "date", "to_jsonb", "to_json", "lpad_disabled",
}


@dataclass(frozen=True)
class Principal:
    user_id: str
    tenant_id: str
    role: str
    name: str = ""
    company: str = ""
    # Claims of the AutoRocket token (AI Boardroom hand-off). All optional; see auth.verify_token.
    agents: tuple[str, ...] | None = None  # None = the token puts no limit on which agents may be opened
    multi_company: bool = False  # "All Companies" view: the token lists 2+ companies (and the home company is one of them)
    companies: tuple[tuple[str, str], ...] = ()  # (id, name) of those companies, only from the verified token
    tally_pages: tuple[str, ...] | None = None  # None = no `tally` claim = no Tally access
    tally_company_ids: tuple[str, ...] | None = None  # None = every Tally company of the tenant

    @property
    def is_admin(self) -> bool:
        return self.role.upper() in ADMIN_ROLES

    @property
    def tier(self) -> str:
        r = self.role.upper()
        return "organization" if r in ORG_OWNER_ROLES else "admin" if r in ADMIN_ROLES else "user"


TIER_LABEL = {"organization": "Organization owner", "admin": "Admin", "user": "User"}
TIER_RULES = {
    "organization": ["Sees every module of this organization (one company at a time)", "All 9 agents including AI CFO and AI Accountant",
                     "Salary, payroll, bank and Tally books", "Can see the SQL behind an answer"],
    "admin": ["Sees every module of this company", "All 9 agents including AI CFO and AI Accountant",
              "Salary, payroll and finance data", "Can see the SQL behind an answer (the Accountant's own SQL is for the organization owner)"],
    "user": ["Sees the modules the AutoRocket screens allow for this login", "AI CFO and AI Accountant are not available",
             "Salary, payroll, bank, Tally and audit data are blocked", "The SQL behind an answer is not shown"],
}


def access_summary(p: Principal, n_agents: int) -> dict:
    return {"tier": p.tier, "tier_label": TIER_LABEL[p.tier], "rules": TIER_RULES[p.tier], "agents": n_agents,
            "company": p.company, "multi_company": p.multi_company,
            "scope": (f"All Companies view: this covers the organization's {len(p.companies)} companies. Each question is run company by company and shown separately; companies are never mixed."
                      if p.multi_company else "Only this company's data. Other companies are never visible.")}


def table_allowed(table: str, p: Principal) -> bool:
    if BLOCKED_TABLE_RE.match(table):
        return False
    if not p.is_admin and USER_BLOCKED_TABLE_RE.match(table):
        return False
    return True


def column_allowed(column: str, p: Principal) -> bool:
    if BLOCKED_COLUMN_RE.search(column):
        return False
    if not p.is_admin and USER_BLOCKED_COLUMN_RE.search(column):
        return False
    return True
