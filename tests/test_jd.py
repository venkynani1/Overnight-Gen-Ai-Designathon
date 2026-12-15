"""Job description import: PDF, Word and pasted text are read on the server and analysed into a builder plan."""
import base64
import io
import zipfile

JD = ("Senior Backend Engineer - Payments\nWe are hiring a Senior Backend Engineer with 7+ years of experience building payment "
      "systems in Java and Python. You will build REST API microservices for card and UPI transaction settlement, reconciliation "
      "and refunds. Skills: Java, Spring, SQL, Kafka, AWS, unit testing, debugging.")


def _pdf(text: str) -> bytes:
    """A minimal one-page PDF with a real text layer."""
    lines = [l.replace("(", "[").replace(")", "]") for l in text.split("\n")]
    content = "BT /F1 10 Tf 40 800 Td 12 TL " + " ".join(f"({l}) Tj T*" for l in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(f"{i} 0 obj\n{o}\nendobj\n".encode())
    x = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs))
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode())
    return out.getvalue()


def _docx(text: str) -> bytes:
    body = "".join(f"<w:p><w:r><w:t>{l.replace('&', '&amp;')}</w:t></w:r></w:p>" for l in text.split("\n"))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


def test_job_description_from_pdf_word_or_text_becomes_a_builder_plan(admin):
    for body in ({"filename": "jd.pdf", "data_b64": base64.b64encode(_pdf(JD)).decode()},
                 {"filename": "jd.docx", "data_b64": base64.b64encode(_docx(JD)).decode()},
                 {"text": JD}):
        r = admin.post("/api/builder/jd", body)
        assert r.status_code == 200, r.text
        a = r.json()["analysis"]
        assert a["seniority"] == "senior" and "java" in a["skills"] and a["languages"] and a["domain"] == "payments", a
        assert 1 <= a["recommended"]["problems"] <= 5 and len(a["recommended"]["difficulties"]) == a["recommended"]["problems"]
        assert "hard" in a["recommended"]["difficulties"] and len(a["topics"]) >= 3
    # the chat uses it: it proposes a plan and asks for the number of problems, each level and the total time
    r = admin.post("/api/builder/chat", {"messages": [{"role": "admin", "text": "Build an assessment from this job description"}], "jd": a}).json()
    assert r["spec"] is None and "How many problems" in r["reply"] and "level" in r["reply"] and "time" in r["reply"]
    msgs = [{"role": "admin", "text": "Build an assessment from this job description"}, {"role": "ai", "text": r["reply"]},
            {"role": "admin", "text": "2 problems, medium and hard, 100 minutes"}]
    r = admin.post("/api/builder/chat", {"messages": msgs, "jd": a}).json()
    msgs += [{"role": "ai", "text": r["reply"]}, {"role": "admin", "text": "yes"}]
    spec = admin.post("/api/builder/chat", {"messages": msgs, "jd": a}).json()["spec"]
    assert spec and len(spec["problems"]) == 2 and spec["minutes"] == 100 and [p["difficulty"] for p in spec["problems"]] == ["medium", "hard"]
    assert spec["title"].startswith("Senior Backend Engineer") and all(10 <= p["public_tests"] + p["hidden_tests"] <= 16 for p in spec["problems"])
    assert "transaction" in spec["problems"][0]["topic"].lower()


def test_unreadable_job_descriptions_get_a_clear_answer(admin):
    assert admin.post("/api/builder/jd", {"text": "too short"}).json()["error"]["code"] == "no_text"
    r = admin.post("/api/builder/jd", {"filename": "old.doc", "data_b64": base64.b64encode(b"\xd0\xcf\x11\xe0 old word").decode()})
    assert r.json()["error"]["code"] == "old_word"
    r = admin.post("/api/builder/jd", {"filename": "scan.pdf", "data_b64": base64.b64encode(_pdf("")).decode()})
    assert r.json()["error"]["code"] == "no_text"
