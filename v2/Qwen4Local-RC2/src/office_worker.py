"""Fixed-format document conversion in a short-lived job, with no external resolver."""
import io
import json
import sys
import zipfile


def check_zip(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = archive.infolist()
        if len(members) > 2500 or sum(m.file_size for m in members) > 64*1024*1024:
            raise ValueError("office archive expands beyond limit")
        for m in members:
            if m.filename.lower().endswith(("vbaproject.bin",".exe")):
                raise ValueError("active embedded data is unsupported")


def read_document(raw, ext):
    if ext in (".txt",".md",".csv",".json"):
        return raw.decode("utf-8-sig")
    if ext == ".pdf":
        from pypdf import PdfReader
        pdf = PdfReader(io.BytesIO(raw),strict=False)
        if pdf.is_encrypted or len(pdf.pages)>1000:
            raise ValueError("encrypted or oversized PDF")
        parts = []
        for index, page in enumerate(pdf.pages,1):
            parts.append(f"\n[page {index}]\n"+(page.extract_text() or ""))
        if not any(p.partition("]\n")[-1].strip() for p in parts):
            raise ValueError("PDF has no text layer; OCR required")
        return "".join(parts)
    if ext == ".docx":
        from docx import Document
        check_zip(raw)
        doc = Document(io.BytesIO(raw))
        parts = []
        for node in doc.iter_inner_content():
            if hasattr(node,"rows"):
                parts.extend("\t".join(c.text for c in r.cells) for r in node.rows)
            else:
                parts.append(node.text)
        return "\n".join(parts)
    if ext == ".xlsx":
        from openpyxl import load_workbook
        check_zip(raw)
        book = load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
        try:
            rows = []
            for sheet in book:
                if (sheet.max_column or 0)*(sheet.max_row or 0)>500000:
                    raise ValueError("oversized sheet")
                rows.append(f"[{sheet.title}]")
                rows.extend("\t".join("" if x is None else str(x) for x in row)
                            for row in sheet.iter_rows(values_only=True))
            return "\n".join(rows)
        finally:
            book.close()
    raise ValueError("unsupported document type")


def compose(data,ext):
    buf = io.BytesIO()
    if ext == ".docx":
        from docx import Document
        from docx.oxml.ns import qn
        from docx.shared import Pt
        title, text = data.get("title",""), data.get("text")
        if (not isinstance(title,str) or len(title)>160 or not isinstance(text,str)
                or not 0 < len(text) <= 500000 or text.count("\n") > 10000):
            raise ValueError("invalid title or body")
        doc = Document()
        normal = doc.styles["Normal"]
        normal.font.name = "Calibri"
        normal.font.size = Pt(11)
        normal._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"),"Microsoft JhengHei")
        if title:
            doc.add_heading(title,0)
        for line in text.splitlines():
            if line.startswith(("## ","# ")):
                doc.add_heading(line.split(" ",1)[1],2 if line.startswith("## ") else 1)
            elif line.startswith("- "):
                doc.add_paragraph(line[2:],"List Bullet")
            else:
                doc.add_paragraph(line)
        doc.save(buf)
    elif ext == ".xlsx":
        from openpyxl import Workbook
        rows = data.get("rows")
        if not isinstance(rows,list) or not rows or len(rows)>20000:
            raise ValueError("invalid rows")
        book = Workbook()
        sheet = book.active
        sheet.freeze_panes = "A2"
        for i,row in enumerate(rows,1):
            if not isinstance(row,list) or len(row)>64:
                raise ValueError("invalid row")
            for j,v in enumerate(row,1):
                if type(v) not in (str,int,float,bool,type(None)) or (isinstance(v,str) and len(v)>32767):
                    raise ValueError("unsupported cell")
                cell = sheet.cell(i,j,value=v)
                if isinstance(v,str):
                    cell.data_type = "s"  # Untrusted generated text stays literal, including '='.
        book.save(buf)
    else:
        raise ValueError("only DOCX and XLSX exports supported")
    return buf.getvalue()


if __name__ == "__main__":
    try:
        action, ext = sys.argv[1:]
        payload = sys.stdin.buffer.read()
        if action == "read":
            content = read_document(payload,ext)
            if len(content)>3000000:
                raise ValueError("text exceeds local limit")
            sys.stdout.buffer.write(content.encode("utf-8"))
        elif action == "write":
            sys.stdout.buffer.write(compose(json.loads(payload),ext))
        else:
            raise ValueError("bad action")
    except Exception as exc:
        sys.stderr.buffer.write((type(exc).__name__+": "+str(exc)[:180]).encode("utf-8"))
        raise SystemExit(2)
