"""External DWG-to-DXF Converter Adapter.

Respects Section 4 architecture: never assumes native Python DWG parsing.
Integrates cleanly with compatible headless CAD engines when installed:
1. ODA File Converter (`ODAFileConverter`)
2. Autodesk AutoCAD Core Console (`accoreconsole.exe`)
"""

from __future__ import annotations

from dataclasses import dataclass
import glob
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


@dataclass(frozen=True)
class DwgConversionResult:
    success: bool
    dxf_bytes: bytes | None
    converter_name: str | None
    converter_path: str | None
    message: str


def detect_dwg_converter() -> tuple[str | None, Path | None]:
    """Detect installed compatible headless DWG->DXF converter."""
    env_override = os.environ.get("DWG_CONVERTER_PATH", "").strip()
    if env_override and Path(env_override).exists():
        p = Path(env_override)
        kind = "ODA_FILE_CONVERTER" if "oda" in p.name.lower() else "AUTOCAD_CORE_CONSOLE"
        return kind, p

    # 1. Check ODA File Converter
    oda_in_path = shutil.which("ODAFileConverter")
    if oda_in_path:
        return "ODA_FILE_CONVERTER", Path(oda_in_path)
    for pattern in (
        r"C:\Program Files\ODA\ODAFileConverter*\ODAFileConverter.exe",
        r"C:\Program Files (x86)\ODA\ODAFileConverter*\ODAFileConverter.exe",
    ):
        matches = sorted(glob.glob(pattern), reverse=True)
        if matches:
            return "ODA_FILE_CONVERTER", Path(matches[0])

    # 2. Check Autodesk AutoCAD Core Console (accoreconsole.exe)
    ac_in_path = shutil.which("accoreconsole")
    if ac_in_path:
        return "AUTOCAD_CORE_CONSOLE", Path(ac_in_path)
    ac_matches = sorted(
        glob.glob(r"C:\Program Files\Autodesk\AutoCAD *\accoreconsole.exe"),
        reverse=True,
    )
    if ac_matches:
        return "AUTOCAD_CORE_CONSOLE", Path(ac_matches[0])

    return None, None


def convert_dwg_to_dxf(dwg_path: str | Path, timeout_seconds: int = 90) -> DwgConversionResult:
    """Convert a .dwg file to ASCII DXF (2010 format) using a compatible installed CAD engine."""
    src = Path(dwg_path).resolve()
    if not src.exists():
        return DwgConversionResult(False, None, None, None, f"Arquivo DWG não encontrado: {src.name}")

    kind, exe = detect_dwg_converter()
    if not kind or not exe:
        return DwgConversionResult(
            success=False,
            dxf_bytes=None,
            converter_name=None,
            converter_path=None,
            message=(
                "Nenhum conversor DWG compatível (ODA File Converter ou AutoCAD Core Console) "
                "foi encontrado neste servidor. Converta para .DXF ou configure DWG_CONVERTER_PATH."
            ),
        )

    with tempfile.TemporaryDirectory(prefix="sqi_dwg_") as tmp_dir:
        tmp = Path(tmp_dir)
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        # Copy with ASCII-safe filename to avoid Windows codepage issues in legacy CAD scripts
        safe_dwg = in_dir / "input_drawing.dwg"
        shutil.copy2(src, safe_dwg)
        expected_dxf = out_dir / "input_drawing.dxf"

        try:
            if kind == "ODA_FILE_CONVERTER":
                cmd = [str(exe), str(in_dir), str(out_dir), "ACAD2010", "DXF", "0", "1", "*.dwg"]
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                    check=False,
                )
            else:
                # Autodesk AutoCAD Core Console headless script (no GUI window)
                script_file = tmp / "convert_to_dxf.scr"
                script_content = f'DXFOUT\r\n"{expected_dxf}"\r\nV\r\n2010\r\n16\r\nQUIT\r\nY\r\n'
                script_file.write_bytes(script_content.encode("ascii"))
                cmd = [str(exe), "/i", str(safe_dwg), "/s", str(script_file), "/l", "en-US"]
                creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    timeout=timeout_seconds,
                    check=False,
                    creationflags=creation_flags,
                )

            if expected_dxf.exists() and expected_dxf.stat().st_size > 100:
                return DwgConversionResult(
                    success=True,
                    dxf_bytes=expected_dxf.read_bytes(),
                    converter_name=kind,
                    converter_path=str(exe),
                    message=f"DWG convertido para DXF 2010 com sucesso via {kind} ({exe.parent.name}).",
                )

            return DwgConversionResult(
                success=False,
                dxf_bytes=None,
                converter_name=kind,
                converter_path=str(exe),
                message=f"Conversor {kind} finalizou (código {proc.returncode}) sem gerar o arquivo DXF.",
            )
        except subprocess.TimeoutExpired:
            return DwgConversionResult(
                success=False,
                dxf_bytes=None,
                converter_name=kind,
                converter_path=str(exe),
                message=f"Timeout de {timeout_seconds}s ao converter DWG via {kind}.",
            )
        except Exception as exc:
            return DwgConversionResult(
                success=False,
                dxf_bytes=None,
                converter_name=kind,
                converter_path=str(exe),
                message=f"Falha ao executar conversor {kind}: {exc}",
            )
