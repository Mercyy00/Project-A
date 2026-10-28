"""Unit tests for core.attachments and attachment routing in JarvisBrain and service."""
from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from google.genai import errors, types

from core.attachments import (
    MAX_INLINE_BYTES,
    MAX_TEXT_CHARS,
    _mime,
    build_parts,
    extract_text,
)
from core.brain import JarvisBrain
from core.service import handle_text


def test_mime_detection() -> None:
    """Test MIME type resolution including custom mappings and fallbacks."""
    assert _mime(Path("audio.m4a")) == "audio/mp4"
    assert _mime(Path("audio.opus")) == "audio/ogg"
    assert _mime(Path("photo.webp")) == "image/webp"
    assert _mime(Path("photo.heic")) == "image/heic"
    assert _mime(Path("sound.mp3")) == "audio/mpeg"
    assert _mime(Path("sound.wav")) == "audio/wav"
    assert _mime(Path("doc.pdf")) == "application/pdf"
    assert _mime(Path("image.png")) == "image/png"
    assert _mime(Path("image.jpg")) == "image/jpeg"
    assert _mime(Path("data.bin")) == "application/octet-stream"


def test_extract_text_plain(tmp_path: Path) -> None:
    """Test plain text extraction from standard text and code files."""
    txt_file = tmp_path / "sample.txt"
    txt_file.write_text("Hello attachment text world!", encoding="utf-8")
    assert extract_text(txt_file) == "Hello attachment text world!"

    py_file = tmp_path / "script.py"
    py_file.write_text("print('hello')", encoding="utf-8")
    assert extract_text(py_file) == "print('hello')"


def test_extract_text_docx(tmp_path: Path) -> None:
    """Test text extraction from Microsoft Word documents."""
    import docx

    doc_file = tmp_path / "sample.docx"
    doc = docx.Document()
    doc.add_paragraph("First paragraph.")
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Cell A"
    table.rows[0].cells[1].text = "Cell B"
    doc.save(str(doc_file))

    extracted = extract_text(doc_file)
    assert extracted is not None
    assert "First paragraph." in extracted
    assert "Cell A | Cell B" in extracted


def test_extract_text_pptx(tmp_path: Path) -> None:
    """Test text extraction from Microsoft PowerPoint presentations."""
    from pptx import Presentation

    ppt_file = tmp_path / "sample.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Jarvis Title Slide"
    prs.save(str(ppt_file))

    extracted = extract_text(ppt_file)
    assert extracted is not None
    assert "--- Slide 1 ---" in extracted
    assert "Jarvis Title Slide" in extracted


def test_extract_text_xlsx(tmp_path: Path) -> None:
    """Test text extraction from Microsoft Excel spreadsheets."""
    import openpyxl

    xlsx_file = tmp_path / "sample.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Telemetry"
    ws.append(["Metric", "Value"])
    ws.append(["CPU", 42])
    wb.save(str(xlsx_file))

    extracted = extract_text(xlsx_file)
    assert extracted is not None
    assert "--- Sheet Telemetry ---" in extracted
    assert "Metric | Value" in extracted
    assert "CPU | 42" in extracted


def test_extract_text_unsupported(tmp_path: Path) -> None:
    """Test that unsupported binary formats return None."""
    bin_file = tmp_path / "sample.unknown"
    bin_file.write_bytes(b"\x00\x01\x02\x03")
    assert extract_text(bin_file) is None


def test_build_parts_native_and_text(tmp_path: Path) -> None:
    """Test build_parts correctly constructs Part objects for native types and text for office docs."""
    img_file = tmp_path / "test.png"
    img_file.write_bytes(b"\x89PNG\r\n\x1a\nfakeimagebytes")

    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("Meeting notes: finish multimodal.", encoding="utf-8")

    missing_file = tmp_path / "non_existent.png"

    parts = build_parts("Analyze these files", [str(img_file), str(txt_file), str(missing_file)])

    assert parts[0] == "Analyze these files"
    # Second should be a Part with inline data
    assert isinstance(parts[1], types.Part)
    assert parts[1].inline_data.mime_type == "image/png"
    # Third should be attached file text
    assert isinstance(parts[2], str)
    assert "[Attached file: notes.txt]" in parts[2]
    assert "Meeting notes: finish multimodal." in parts[2]
    # Fourth should record missing file
    assert parts[3] == "[Attachment missing: non_existent.png]"


def test_build_parts_oversized(tmp_path: Path) -> None:
    """Test that native attachments larger than MAX_INLINE_BYTES produce an oversized notice."""
    img_file = tmp_path / "large.jpg"
    img_file.write_bytes(b"large image content here")

    with patch("core.attachments.MAX_INLINE_BYTES", 5):
        parts = build_parts("Examine this", [str(img_file)])
        assert any("too large to analyze (max 20 MB)" in str(p) for p in parts)


@patch("core.brain.load_api_key", return_value="dummy_api_key")
def test_brain_chat_with_attachments(mock_key: MagicMock, tmp_path: Path) -> None:
    """Test JarvisBrain._chat_with_attachments multimodal dispatch."""
    brain = JarvisBrain()
    brain.chat_session = MagicMock()
    mock_resp = MagicMock()
    mock_resp.text = "The document describes system architecture and modular contracts."
    brain.chat_session.send_message.return_value = mock_resp

    txt_file = tmp_path / "doc.txt"
    txt_file.write_text("System architecture details", encoding="utf-8")

    response = brain.chat("Summarize this document", attachments=[str(txt_file)])

    assert "The document describes system architecture" in response
    assert brain.chat_session.send_message.called
    sent_parts = brain.chat_session.send_message.call_args[0][0]
    assert any("[Attached file: doc.txt]" in str(p) for p in sent_parts)
    assert any(h.get("role") == "user" and "[attached: doc.txt]" in h.get("content", "") for h in brain.history)
    assert any(h.get("role") == "model" and "The document describes" in h.get("content", "") for h in brain.history)


@patch("core.brain.load_api_key", return_value="dummy_api_key")
def test_brain_chat_empty_input_no_attachments(mock_key: MagicMock) -> None:
    """Test JarvisBrain.chat returns prompt when both text and attachments are absent."""
    brain = JarvisBrain()
    assert brain.chat("") == "I am listening. How can I assist you?"
    assert brain.chat("", attachments=[]) == "I am listening. How can I assist you?"


@patch("core.brain.load_api_key", return_value="dummy_api_key")
def test_brain_chat_api_error_handling(mock_key: MagicMock, tmp_path: Path) -> None:
    """Test JarvisBrain._chat_with_attachments gracefully handles APIError."""
    brain = JarvisBrain()
    brain.chat_session = MagicMock()
    err = errors.APIError(429, {"error": {"message": "Rate limit exceeded"}})
    brain.chat_session.send_message.side_effect = err

    txt_file = tmp_path / "file.txt"
    txt_file.write_text("Sample", encoding="utf-8")

    reply = brain.chat("Analyze", attachments=[str(txt_file)])
    assert "I couldn't process the attachment: Rate limit exceeded" in reply


@pytest.mark.asyncio
@patch("core.service.get_brain")
async def test_handle_text_with_attachments(mock_get_brain: MagicMock, tmp_path: Path) -> None:
    """Test service.handle_text properly passes attachments to the brain."""
    mock_brain = MagicMock()
    mock_brain.chat.return_value = "Detailed attachment analysis report."
    mock_brain.last_tool_steps = []
    mock_brain.is_interrupted = False
    mock_get_brain.return_value = mock_brain

    pdf_file = tmp_path / "report.pdf"
    pdf_file.write_bytes(b"%PDF-1.4 sample")

    res = await handle_text(
        text="",
        source="ui",
        attachments=[str(pdf_file)],
    )

    assert res["text"] == "Detailed attachment analysis report."
    mock_brain.chat.assert_called_once()
    args, kwargs = mock_brain.chat.call_args
    # Verify attachments was passed
    assert str(pdf_file) in (args[3] if len(args) > 3 and args[3] else kwargs.get("attachments", []))


@pytest.mark.asyncio
async def test_handle_text_empty_and_no_attachments() -> None:
    """Test handle_text returns listening prompt if both text and attachments are empty."""
    res = await handle_text(text="", source="ws", attachments=[])
    assert res["text"] == "I am listening. How can I assist you?"
