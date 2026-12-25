"""Comprehensive Tests A-F & Section 15 E2E Acceptance Test for Document Management & PDF Automation.

Executes REAL Word (.docx) template upload, placeholder detection, field mapping,
docxtpl rendering, real DOCX -> PDF conversion, pypdf integrity & text verification,
versioning immutability, idempotency, and RBAC isolation.
"""
import hashlib
import io
import os
from docx import Document as DocxDoc
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.auth import create_access_token, get_password_hash
from app.main import app
from app.models import (
    DocumentAuditLog,
    DocumentCategory,
    DocumentTemplate,
    DocumentTemplateField,
    Employee,
    GeneratedDocument,
    Notification,
    User,
)

client = TestClient(app)


def _build_internship_certificate_docx(version_banner: str = "VERSION ONE") -> bytes:
    """Create a realistic formatted Word (.docx) Internship Completion Certificate with header, footer & table."""
    doc = DocxDoc()
    doc.sections[0].header.paragraphs[0].text = "{{company_name}} — OFFICIAL LETTERHEAD"
    doc.sections[0].footer.paragraphs[0].text = "Confidential Document | Ref: {{document_number}}"
    doc.add_heading("CERTIFICATE OF INTERNSHIP COMPLETION", level=1)
    doc.add_paragraph(f"Template Banner: {version_banner}")
    doc.add_paragraph(
        "This is to certify that {{employee_name}} (Employee ID: {{employee_id}}) "
        "completed an internship as {{designation}} in the {{department}} department at {{company_name}}."
    )
    tbl = doc.add_table(rows=4, cols=2)
    tbl.style = "Table Grid"
    rows = [
        ("Start Date", "{{joining_date}}"),
        ("End Date", "{{end_date}}"),
        ("Project Name", "{{project_name}}"),
        ("Issue Date", "{{issue_date}}"),
    ]
    for i, (k, v) in enumerate(rows):
        tbl.cell(i, 0).text = k
        tbl.cell(i, 1).text = v
    doc.add_paragraph("Authorized Signatory: {{signatory_name}}")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_document_management_end_to_end_pdf_and_versioning(db_session):
    """Tests A-F & Section 15 Acceptance Test: Upload -> Map -> Test PDF -> Activate -> Generate PDF -> Verify PDF -> Versioning -> RBAC."""
    emp_a = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    emp_b = db_session.query(Employee).filter(Employee.employee_id == "EXP-104").first()
    orig_a, orig_b = emp_a.user_id, emp_b.user_id
    created_uids = []
    tpl_ids = []
    doc_ids = []
    cleanup_files = []

    try:
        u_hr = User(
            username="docmgmt_hr",
            email="docmgmt_hr@example.com",
            password_hash=get_password_hash("DocMgmtHrPass2026!"),
            role="HR_ADMIN",
            account_status="ACTIVE",
            token_version=1,
        )
        u_emp_a = User(
            username="docmgmt_emp_a",
            email="docmgmt_emp_a@example.com",
            password_hash=get_password_hash("DocMgmtEmpAPass2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        u_emp_b = User(
            username="docmgmt_emp_b",
            email="docmgmt_emp_b@example.com",
            password_hash=get_password_hash("DocMgmtEmpBPass2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add_all([u_hr, u_emp_a, u_emp_b])
        db_session.flush()
        created_uids = [u_hr.id, u_emp_a.id, u_emp_b.id]
        emp_a.user_id = u_emp_a.id
        emp_b.user_id = u_emp_b.id
        db_session.commit()

        hr_hdr = {"Authorization": f"Bearer {create_access_token({'sub': u_hr.username, 'role': 'HR_ADMIN', 'token_version': 1})}"}
        emp_a_hdr = {"Authorization": f"Bearer {create_access_token({'sub': u_emp_a.username, 'role': 'EMPLOYEE', 'token_version': 1})}"}
        emp_b_hdr = {"Authorization": f"Bearer {create_access_token({'sub': u_emp_b.username, 'role': 'EMPLOYEE', 'token_version': 1})}"}

        # --- Categories & Company Settings ---
        cats_res = client.get("/api/documents/categories", headers=hr_hdr)
        assert cats_res.status_code == 200
        intern_cat = next(c for c in cats_res.json() if c["code"] == "INTERNSHIP_COMPLETION_CERTIFICATE")

        set_res = client.put(
            "/api/documents/settings",
            headers=hr_hdr,
            json={
                "company_name": "Expandit Technologies Pvt. Ltd.",
                "company_address": "Bengaluru, India",
                "company_email": "hr@expandit.in",
                "company_phone": "+91-8000000000",
                "company_website": "https://expandit.in",
                "default_signatory_name": "Ankit Raj",
                "default_signatory_designation": "Director",
                "document_number_prefix": "EXP",
            },
        )
        assert set_res.status_code == 200

        # --- Test A: Reject invalid Word file & accept valid .docx with placeholder detection ---
        bad_up = client.post(
            "/api/documents/templates",
            headers=hr_hdr,
            data={"name": "Bad File", "category_id": str(intern_cat["id"])},
            files={"file": ("bad.docx", b"NOT_A_REAL_DOCX", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert bad_up.status_code == 400

        # Unauthorized Employee cannot upload templates (403)
        unauth_up = client.post(
            "/api/documents/templates",
            headers=emp_a_hdr,
            data={"name": "Unauth", "category_id": str(intern_cat["id"])},
            files={"file": ("cert.docx", _build_internship_certificate_docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert unauth_up.status_code == 403

        up_v1 = client.post(
            "/api/documents/templates",
            headers=hr_hdr,
            data={"name": "Internship Completion Certificate", "category_id": str(intern_cat["id"]), "description": "Standard v1"},
            files={"file": ("intern_cert_v1.docx", _build_internship_certificate_docx("VERSION ONE"), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert up_v1.status_code == 201
        tpl_v1 = up_v1.json()["template"]
        tpl_ids.append(tpl_v1["id"])
        cleanup_files.append(db_session.query(DocumentTemplate).filter(DocumentTemplate.id == tpl_v1["id"]).first().storage_path)

        detected = set(tpl_v1["detected_placeholders"])
        for expected_ph in ("employee_name", "employee_id", "designation", "department", "joining_date", "end_date", "project_name", "company_name", "signatory_name"):
            assert expected_ph in detected

        # Save validated field mappings (rejects invalid DB mapping with 400)
        fields_v1 = up_v1.json()["fields"]
        bad_map = client.put(
            f"/api/documents/templates/{tpl_v1['id']}/fields",
            headers=hr_hdr,
            json={"fields": [{**fields_v1[0], "data_source": "EMPLOYEE_DB", "database_field_mapping": "employee.nonexistent_col"}]},
        )
        assert bad_map.status_code == 400

        save_map = client.put(f"/api/documents/templates/{tpl_v1['id']}/fields", headers=hr_hdr, json={"fields": fields_v1})
        assert save_map.status_code == 200

        # Inactive template cannot be used for generation (400)
        inactive_gen = client.post(
            "/api/documents/generate",
            headers=hr_hdr,
            json={"employee_id": "EXP-101", "template_id": tpl_v1["id"], "field_values": {"end_date": "2026-12-20", "project_name": "HRMS PDF"}, "sync": True},
        )
        assert inactive_gen.status_code == 400

        # Test template DOCX & PDF generation before activation
        test_res = client.post(
            f"/api/documents/templates/{tpl_v1['id']}/test",
            headers=hr_hdr,
            json={"sample_values": {"project_name": "Sample AI Project", "end_date": "2026-12-20"}},
        )
        assert test_res.status_code == 200
        assert test_res.json()["valid"] is True
        assert test_res.json()["pages"] >= 1

        # Activate v1
        act_v1 = client.put(f"/api/documents/templates/{tpl_v1['id']}", headers=hr_hdr, json={"is_active": True})
        assert act_v1.status_code == 200
        assert act_v1.json()["is_active"] is True

        # --- Test B: Prefill + Required validation + Forged read-only DB field ignored ---
        pf = client.get(f"/api/documents/prefill?template_id={tpl_v1['id']}&employee_id=EXP-101", headers=hr_hdr)
        assert pf.status_code == 200
        pf_map = {f["placeholder_name"]: f for f in pf.json()["fields"]}
        assert pf_map["employee_name"]["resolved_value"] == emp_a.name

        # Missing required manual field (project_name) rejected with 400
        miss_gen = client.post(
            "/api/documents/generate",
            headers=hr_hdr,
            json={"employee_id": "EXP-101", "template_id": tpl_v1["id"], "field_values": {"end_date": "2026-12-20"}, "sync": True},
        )
        assert miss_gen.status_code == 400

        # --- Test C & Section 15 E2E: Preview + Generate REAL PDF + Idempotency ---
        gen_payload = {
            "employee_id": "EXP-101",
            "template_id": tpl_v1["id"],
            "field_values": {
                "employee_name": "FORGED HACKER NAME",  # Must be ignored because employee_name is read-only EMPLOYEE_DB!
                "end_date": "2026-12-20",
                "project_name": "HRMS PDF Automation Engine",
            },
            "idempotency_key": "e2e-cert-exp101-v1",
            "sync": True,
        }
        prev = client.post("/api/documents/preview", headers=hr_hdr, json=gen_payload)
        assert prev.status_code == 200
        assert emp_a.name in "\n".join(prev.json()["preview_lines"])
        assert "FORGED HACKER NAME" not in "\n".join(prev.json()["preview_lines"])

        gen1 = client.post("/api/documents/generate", headers=hr_hdr, json=gen_payload)
        assert gen1.status_code == 202
        doc1_id = gen1.json()["id"]
        doc_ids.append(doc1_id)
        assert gen1.json()["job_status"] == "COMPLETED"

        # Duplicate request with same idempotency_key returns existing doc without duplicate creation
        gen_dup = client.post("/api/documents/generate", headers=hr_hdr, json=gen_payload)
        assert gen_dup.status_code == 202
        assert gen_dup.json()["id"] == doc1_id
        assert gen_dup.json()["deduplicated"] is True

        doc1_row = db_session.query(GeneratedDocument).filter(GeneratedDocument.id == doc1_id).first()
        cleanup_files.extend([doc1_row.docx_storage_path, doc1_row.pdf_storage_path])

        # Download & inspect REAL PDF via pypdf
        pdf_res = client.get(f"/api/documents/{doc1_id}/download?format=pdf", headers=hr_hdr)
        assert pdf_res.status_code == 200
        assert pdf_res.content.startswith(b"%PDF-")
        pdf_v1_sha = hashlib.sha256(pdf_res.content).hexdigest()

        reader = PdfReader(io.BytesIO(pdf_res.content))
        assert len(reader.pages) >= 1
        pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
        assert emp_a.name in pdf_text
        assert emp_a.designation in pdf_text
        assert "HRMS PDF Automation Engine" in pdf_text
        assert "Expandit Technologies Pvt. Ltd." in pdf_text
        assert "2026-12-20" in pdf_text
        assert "{{" not in pdf_text
        assert "FORGED HACKER NAME" not in pdf_text

        # --- Test D: Employee Document History & Strict Access Control ---
        assert any(d["id"] == doc1_id for d in client.get("/api/documents", headers=hr_hdr).json())
        assert any(d["id"] == doc1_id for d in client.get("/api/employees/EXP-101/documents", headers=emp_a_hdr).json())
        assert client.get(f"/api/documents/{doc1_id}/download?format=pdf", headers=emp_a_hdr).status_code == 200

        # Another employee (EXP-104) is strictly DENIED access (403/404)
        assert client.get("/api/employees/EXP-101/documents", headers=emp_b_hdr).status_code == 403
        assert client.get(f"/api/documents/{doc1_id}/download?format=pdf", headers=emp_b_hdr).status_code == 404

        # --- Test E: Template Versioning (v2 uploaded & activated; v1 retained & old PDF immutable) ---
        up_v2 = client.post(
            "/api/documents/templates",
            headers=hr_hdr,
            data={"name": "Internship Completion Certificate", "category_id": str(intern_cat["id"]), "parent_template_id": str(tpl_v1["id"])},
            files={"file": ("intern_cert_v2.docx", _build_internship_certificate_docx("VERSION TWO"), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert up_v2.status_code == 201
        tpl_v2 = up_v2.json()["template"]
        tpl_ids.append(tpl_v2["id"])
        assert tpl_v2["version"] == 2
        cleanup_files.append(db_session.query(DocumentTemplate).filter(DocumentTemplate.id == tpl_v2["id"]).first().storage_path)

        assert client.put(f"/api/documents/templates/{tpl_v2['id']}", headers=hr_hdr, json={"is_active": True}).status_code == 200

        gen2 = client.post(
            "/api/documents/generate",
            headers=hr_hdr,
            json={
                "employee_id": "EXP-101",
                "template_id": tpl_v2["id"],
                "field_values": {"end_date": "2026-12-24", "project_name": "Phase 2 Analytics"},
                "sync": True,
            },
        )
        assert gen2.status_code == 202
        doc2_id = gen2.json()["id"]
        doc_ids.append(doc2_id)
        doc2_row = db_session.query(GeneratedDocument).filter(GeneratedDocument.id == doc2_id).first()
        cleanup_files.extend([doc2_row.docx_storage_path, doc2_row.pdf_storage_path])

        # Verify v2 PDF contains VERSION TWO and v1 PDF is completely unchanged!
        pdf2_res = client.get(f"/api/documents/{doc2_id}/download?format=pdf", headers=hr_hdr)
        pdf2_text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf2_res.content)).pages)
        assert "VERSION TWO" in pdf2_text

        pdf1_again = client.get(f"/api/documents/{doc1_id}/download?format=pdf", headers=hr_hdr)
        assert hashlib.sha256(pdf1_again.content).hexdigest() == pdf_v1_sha

        # --- Test F: Missing employee & missing template errors ---
        assert client.post("/api/documents/generate", headers=hr_hdr, json={"employee_id": "NO-SUCH-EMP", "template_id": tpl_v2["id"], "field_values": {}, "sync": True}).status_code == 404
        assert client.post("/api/documents/generate", headers=hr_hdr, json={"employee_id": "EXP-101", "template_id": 999999, "field_values": {}, "sync": True}).status_code == 404
    finally:
        db_session.query(Notification).filter(Notification.event_type == "LETTER_ISSUED").delete(synchronize_session=False)
        if doc_ids:
            db_session.query(DocumentAuditLog).filter(DocumentAuditLog.document_id.in_(doc_ids)).delete(synchronize_session=False)
            db_session.query(GeneratedDocument).filter(GeneratedDocument.id.in_(doc_ids)).delete(synchronize_session=False)
        if tpl_ids:
            db_session.query(DocumentAuditLog).filter(DocumentAuditLog.template_id.in_(tpl_ids)).delete(synchronize_session=False)
            db_session.query(DocumentTemplateField).filter(DocumentTemplateField.template_id.in_(tpl_ids)).delete(synchronize_session=False)
            db_session.query(DocumentTemplate).filter(DocumentTemplate.id.in_(tpl_ids)).delete(synchronize_session=False)
        emp_a.user_id = orig_a
        emp_b.user_id = orig_b
        db_session.commit()
        if created_uids:
            db_session.query(User).filter(User.id.in_(created_uids)).delete(synchronize_session=False)
            db_session.commit()
        for p in cleanup_files:
            if p and os.path.exists(p):
                os.remove(p)
