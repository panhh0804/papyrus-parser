"""Command-line interface for Papyrus."""

import os
import sys
import json
import tempfile
import traceback
from contextlib import contextmanager, nullcontext
from pathlib import Path
from threading import Lock
from typing import Optional

import click

from . import __version__
from .cache import cache_info, cache_key, clear_cache, load_cached_result, store_cached_result
from .detector import detect_file_type
from .errors import (
    UnsupportedFormatError,
    ensure_non_empty_output,
    friendly_error_message,
    validate_document_file,
)
from .images import append_image_section, default_image_dir, extract_images
from .metadata import merge_metadata
from .progress import show_document_progress
from .router import route_file, get_path_reason
from .parsers.fast_path import parse_with_fast_path
from .parsers.heavy_path import parse_with_marker
from .settings import load_config
from .utils import echo, secho


def _do_parse(
    file_path: str,
    output_format: str,
    force_heavy: bool,
    force_fast: bool,
    verbose: bool,
    numbers: list[int] | None = None,
    by_page: bool = False,
    page_markers: bool = False,
) -> dict:
    """Inner parse routine without retry logic."""
    if output_format not in {"markdown", "json"}:
        raise ValueError(f"Unsupported output format: {output_format}")
    if force_heavy and force_fast:
        raise ValueError("Cannot use both --use-heavy and --use-fast")

    file_type = detect_file_type(file_path)
    if verbose:
        echo(f"📄 File: {file_path}", err=True)
        echo(f"📋 Type: {file_type}", err=True)

    route = route_file(file_path, force_heavy=force_heavy, force_fast=force_fast, pages=numbers)
    if route == "unsupported":
        raise UnsupportedFormatError(f"Unsupported file type: {file_type}")
    if verbose:
        reason = get_path_reason(route, file_path)
        echo(f"🔄 {reason}", err=True)
        if numbers is None:
            show_document_progress(file_path, file_type=file_type)
        else:
            echo(f"Selected {len(numbers)} PDF pages", err=True)

    def parse(heavy):
        if numbers is not None:
            from .pdf_pages import parse_pages

            return parse_pages(file_path, numbers, output_format, heavy, by_page, page_markers)
        parser = parse_with_marker if heavy else parse_with_fast_path
        return parser(file_path, output_format=output_format)

    if route == "heavy":
        try:
            result = parse(True)
        except Exception as exc:
            if force_heavy and not isinstance(exc, ImportError):
                raise
            if force_heavy or verbose:
                secho(
                    f"Marker unavailable, using fast parser: {str(exc)[:100]}",
                    fg="yellow",
                    err=True,
                )
            result = parse(False)
    else:
        result = parse(False)
    ensure_non_empty_output(result, file_path)
    return result


def _format_parse_error(file_path: str, original_err: Exception, retry_err: Exception) -> str:
    """Build a user-friendly error message for unrecoverable parse failures."""
    path = Path(file_path)
    try:
        size = path.stat().st_size
        size_str = f"{size} bytes ({size / 1024:.1f} KB)"
    except OSError:
        size_str = "unknown size"
    file_type = detect_file_type(file_path)
    return (
        f"Failed to parse {file_path}\n"
        f"  Detected type: {file_type}\n"
        f"  File size: {size_str}\n"
        f"  Original error: {original_err}\n"
        f"  Retry with fast parser also failed: {retry_err}\n\n"
        f"Suggestions:\n"
        f"  1. Check if the file opens correctly in a PDF viewer\n"
        f"  2. Re-download or re-copy the file if it might be incomplete\n"
        f"  3. Close other programs that may have the file open\n"
        f"  4. For password-protected PDFs, unlock them first\n"
        f'  5. Try --use-fast explicitly: papyrus "{file_path}" --use-fast'
    )


def parse_document(
    file_path: str,
    output_format: str = "markdown",
    force_heavy: bool = False,
    force_fast: bool = False,
    use_cache: Optional[bool] = None,
    extract_images_flag: bool = False,
    image_dir: Optional[str] = None,
    image_reference_dir: Optional[str] = None,
    verbose: bool = False,
    pages: str | None = None,
    by_page: bool = False,
    page_markers: bool = False,
    info: bool = False,
    toc: bool = False,
) -> dict:
    """
    Parse a document and return content.
    This function is used by both CLI and MCP server.
    Args:
        file_path: Path to the document
        output_format: Output format ("markdown" or "json")
        force_heavy: Force use of heavy parser
        force_fast: Force use of fast parser
        use_cache: Use content-addressed result cache
        extract_images_flag: Extract embedded images to disk
        image_dir: Directory for extracted images
        image_reference_dir: Directory used to build Markdown-relative paths
        pages: One-based PDF page numbers or ranges, e.g. "2,4-7"
        by_page: Include page records in JSON
        page_markers: Add HTML page comments to text
        info: Read metadata and native PDF character counts
        toc: Read PDF bookmarks
        verbose: Show detailed parsing information
    Returns:
        Dict with "content" and "format" keys
    Raises:
        FileNotFoundError: If file doesn't exist or isn't readable
        ValueError: For invalid parameters or unsupported file types
    """
    # Validate file exists and is readable
    file = Path(file_path)
    if not file.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    if not file.is_file():
        raise ValueError(f"Not a file: {file_path}")
    if not os.access(file_path, os.R_OK):
        raise PermissionError(f"Cannot read file (permission denied): {file_path}")
    validate_document_file(file_path)
    if force_fast and force_heavy:
        raise ValueError("Cannot use both --use-heavy and --use-fast")
    if output_format not in ("markdown", "json"):
        raise ValueError(f"Unsupported output format: {output_format}")
    kind = detect_file_type(file_path)
    paginated = pages is not None or by_page or page_markers
    if (paginated or toc) and kind != "pdf":
        raise ValueError("--pages, --by-page, --page-markers and --toc require a PDF")
    if info or toc:
        if extract_images_flag or by_page or page_markers:
            raise ValueError("Preview cannot be combined with image extraction or page formatting")
        from .pdf_pages import preview

        return preview(file_path, output_format, info, toc, pages)

    numbers = None
    if paginated:
        from .pdf_pages import selected_pages

        numbers = selected_pages(file_path, pages)
    if by_page:
        output_format = "json"

    if use_cache is None:
        use_cache = kind not in {"txt", "markdown"} and load_config()["cache"]

    result = key = None
    if use_cache:
        options = (
            {"pages": numbers, "by_page": by_page, "markers": page_markers} if paginated else None
        )
        try:
            key = cache_key(file_path, output_format, force_heavy, force_fast, options=options)
            result = load_cached_result(file_path, output_format, force_heavy, force_fast, key=key)
        except OSError as exc:
            key = None
            if verbose:
                echo(f"Cache unavailable: {exc}", err=True)
    if result is not None:
        if verbose:
            echo("⚡ Cache hit", err=True)
    else:

        def parse(heavy, fast):
            return _do_parse(
                file_path, output_format, heavy, fast, verbose, numbers, by_page, page_markers
            )

        try:
            result = parse(force_heavy, force_fast)
        except Exception as first_err:
            msg = str(first_err).lower()
            stream_error = "stream" in msg and ("close" in msg or "read" in msg)
            if force_fast or force_heavy or not ("premature close" in msg or stream_error):
                raise
            if verbose:
                echo("Stream error, retrying with fast parser", err=True)
            try:
                result = parse(False, True)
            except Exception as retry_err:
                raise RuntimeError(
                    _format_parse_error(file_path, first_err, retry_err)
                ) from retry_err
        result = merge_metadata(result, file_path)
        if key:
            result["metadata"].update(cache_hit=False, cache_key=key)
            try:
                saved = store_cached_result(
                    file_path, output_format, force_heavy, force_fast, result, key=key
                )
            except OSError:
                saved = False
            if not saved and verbose:
                echo("Cache write failed. Continuing without cache.", err=True)

    return _maybe_extract_images(
        result,
        file_path,
        output_format,
        extract_images_flag,
        image_dir,
        image_reference_dir,
        verbose,
    )


def _maybe_extract_images(
    result: dict,
    file_path: str,
    output_format: str,
    extract_images_flag: bool,
    image_dir: Optional[str],
    image_reference_dir: Optional[str],
    verbose: bool,
) -> dict:
    """Attach extracted image assets to a parse result when requested."""
    if not extract_images_flag:
        return result

    target_dir = image_dir or str(default_image_dir(file_path))
    images = extract_images(
        file_path,
        target_dir,
        reference_dir=image_reference_dir,
        pages=result.get("metadata", {}).get("selected_pages"),
    )
    result.setdefault("assets", {})["images"] = images
    metadata = result.setdefault("metadata", {})
    metadata["images_extracted"] = len(images)
    metadata["image_dir"] = str(Path(target_dir).expanduser().resolve())
    if output_format == "markdown":
        result["content"] = append_image_section(result.get("content", ""), images)
    if verbose:
        echo(f"🖼 Extracted {len(images)} images to {metadata['image_dir']}", err=True)
    return result


@contextmanager
def _input_file_from_cli(file_path: str):
    """Yield a real file path, materializing stdin when file_path is '-'."""
    if file_path != "-":
        yield file_path
        return

    data = sys.stdin.buffer.read()
    if not data:
        raise ValueError("No data received on stdin")
    suffix = _stdin_suffix(data)
    tmp = tempfile.NamedTemporaryFile(prefix="papyrus-stdin-", suffix=suffix, delete=False)
    try:
        tmp.write(data)
        tmp.close()
        yield tmp.name
    finally:
        try:
            Path(tmp.name).unlink()
        except OSError:
            pass


def _stdin_suffix(data: bytes) -> str:
    """Choose a useful temporary suffix for stdin content."""
    if data.startswith(b"%PDF"):
        return ".pdf"
    try:
        data.decode("utf-8")
        return ".txt"
    except UnicodeDecodeError:
        return ".input"


def _output_text(result: dict, output_format: str) -> str:
    if output_format == "json":
        return json.dumps(result, ensure_ascii=False, indent=2)
    return result["content"]


def _write_or_echo(output_text: str, output: Optional[str], stdout: bool, verbose: bool) -> None:
    if output and not stdout:
        Path(output).write_text(output_text, encoding="utf-8")
        if verbose:
            echo(f"✅ Saved to: {output}", err=True)
    else:
        click.echo(output_text)


@click.command()
@click.argument("file_paths", nargs=-1, required=True, type=click.Path())
@click.option("--pages", help="PDF pages, starting at 1. Example: 1,3-5")
@click.option("--by-page", is_flag=True, help="Return JSON with one record per PDF page.")
@click.option("--page-markers", is_flag=True, help="Insert PDF page comments in the text.")
@click.option(
    "--info", is_flag=True, help="Show metadata and PDF character counts without conversion."
)
@click.option("--toc", is_flag=True, help="List embedded PDF bookmarks without conversion.")
@click.option(
    "--format",
    "-f",
    type=click.Choice(["markdown", "json"]),
    default=None,
    help="Output format (markdown or json). Defaults to ~/.papyrus/config.toml or markdown.",
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    default=None,
    help="Output file path (stdout if not specified)",
)
@click.option(
    "--stdout",
    is_flag=True,
    help="Force output to stdout even when --output is set",
)
@click.option(
    "--use-heavy",
    is_flag=True,
    default=None,
    help="Force use of heavy parser (marker with OCR)",
)
@click.option(
    "--use-fast",
    is_flag=True,
    default=None,
    help="Force use of fast parser (pymupdf4llm/markitdown)",
)
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    help="Show detailed parsing information",
)
@click.option(
    "--cache/--no-cache", default=None, help="Override caching. Plain text skips it by default."
)
@click.option(
    "--extract-images",
    is_flag=True,
    help="Extract embedded PDF/PPTX/DOCX images to disk and add asset references",
)
@click.option(
    "--image-dir",
    type=click.Path(),
    default=None,
    help="Directory for --extract-images (default: <output>_images or <input>_images)",
)
def main(
    file_paths: tuple[str, ...],
    format: Optional[str],
    output: Optional[str],
    stdout: bool,
    use_heavy: bool,
    use_fast: bool,
    verbose: bool,
    cache: Optional[bool],
    extract_images: bool,
    image_dir: Optional[str],
    pages: Optional[str],
    by_page: bool,
    page_markers: bool,
    info: bool,
    toc: bool,
):
    """Parse one or more documents to Markdown or JSON.

    \b
    papyrus homework.pdf --pages 1,3-5 --by-page
    papyrus --format json report.pdf slides.pptx -o results.json
    papyrus --info --toc report.pdf
    """
    config = load_config()
    if by_page and format == "markdown":
        raise click.UsageError("--by-page requires JSON. Use --page-markers for Markdown.")
    if file_paths.count("-") > 1:
        raise click.UsageError("Standard input can be read only once.")
    if image_dir and len(file_paths) > 1:
        raise click.UsageError("Use --image-dir only with a single input.")
    output_format = "json" if by_page else format or config["format"]
    multiple = len(file_paths) > 1
    target = output if not stdout else None
    if target and any(Path(f).resolve() == Path(target).resolve() for f in file_paths if f != "-"):
        raise click.UsageError("Output must be different from every input file.")
    force_heavy, force_fast = _parser_flags(use_heavy, use_fast, config)
    results = []
    failed = False
    for index, source in enumerate(file_paths, 1):
        try:
            with _input_file_from_cli(source) as real_path:
                assets = image_dir
                if extract_images and not assets:
                    if multiple:
                        parent = Path(target).parent if target else Path.cwd()
                        assets = str(parent / f"{index}-{Path(real_path).name}_images")
                    else:
                        assets = str(default_image_dir(real_path, target))
                result = parse_document(
                    real_path,
                    output_format=output_format,
                    force_heavy=force_heavy,
                    force_fast=force_fast,
                    use_cache=cache,
                    extract_images_flag=extract_images,
                    image_dir=assets,
                    image_reference_dir=str(Path(target).parent if target else Path.cwd()),
                    verbose=verbose,
                    pages=pages,
                    by_page=by_page,
                    page_markers=page_markers,
                    info=info,
                    toc=toc,
                )
        except Exception as exc:
            message = friendly_error_message(exc, source)
            click.secho(f"Error: {message}", fg="red", err=True)
            if verbose:
                traceback.print_exc(file=sys.stderr)
            if not multiple:
                raise click.exceptions.Exit(1)
            failed = True
            result = {"error": message}
        if multiple:
            result["source"] = source
        results.append(result)

    if not multiple:
        text = _output_text(results[0], output_format)
    elif output_format == "json":
        text = json.dumps(results, ensure_ascii=False, indent=2)
    else:
        text = "\n\n---\n\n".join(
            f"# {r['source']}\n\n{r['content']}" for r in results if "content" in r
        )
    if text or not failed:
        try:
            _write_or_echo(text, target, stdout, verbose)
        except OSError as exc:
            raise click.ClickException(str(exc)) from exc
    if failed:
        raise click.exceptions.Exit(1)


def _parser_flags(heavy, fast, config):
    if heavy and fast:
        raise click.UsageError("Cannot use both --use-heavy and --use-fast")
    if heavy or fast:
        return bool(heavy), bool(fast)
    return config["use_heavy"], config["use_fast"]


class PapyrusGroup(click.Group):
    def parse_args(self, ctx, args):
        # Parse options work on either side of the path. Keep top-level
        # flags and explicit subcommands in Click's normal dispatch path.
        if args and args[0] not in self.commands and args[0] not in {"--help", "-h", "--version"}:
            args = ["parse", *args]
        return super().parse_args(ctx, args)


@click.group(cls=PapyrusGroup, context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(version=__version__, prog_name="papyrus")
def cli():
    """Parse documents with papyrus [OPTIONS] FILE... or use a command.

    Try papyrus parse --help for conversion, PDF preview and page options.
    """
    pass


@cli.command("doctor")
@click.option("--json", "as_json", is_flag=True, help="Print machine-readable diagnostics.")
def doctor_cmd(as_json):
    """Check installed backends and cache access without loading OCR weights."""
    from .doctor import diagnose

    report = diagnose()
    if as_json:
        click.echo(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        click.echo(f"Papyrus {__version__} ({sys.executable})")
        for check in report["checks"]:
            click.echo(f"[{check['status']}] {check['name']}: {check['detail']}")
    if not report["ok"]:
        raise click.exceptions.Exit(1)


@cli.command("search")
@click.argument("file_path", type=click.Path(exists=True, dir_okay=False))
@click.argument("query")
@click.option("--pages", help="Search PDF pages such as 3 or 1,3-5.")
@click.option(
    "--limit", type=click.IntRange(min=1), default=10, show_default=True,
    help="Maximum number of matching pages.",
)
@click.option("--format", "-f", "output_format", type=click.Choice(["text", "json"]), default="text")
def search_cmd(file_path, query, pages, limit, output_format):
    """Find a literal phrase in PDF text, ignoring case. Skip OCR and Markdown."""
    from .search import search_pdf

    try:
        result = search_pdf(file_path, query, pages, limit)
    except Exception as exc:
        raise click.ClickException(friendly_error_message(exc, file_path)) from exc
    if output_format == "json":
        click.echo(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    elif not result["matches"]:
        click.echo(result.get("hint", "No matches in native PDF text."))
    else:
        for hit in result["matches"]:
            click.echo(f"Page {hit['page']}: {hit['snippet']}")
        if result["truncated"]:
            click.echo("More matching pages. Increase --limit or narrow --pages.")


@cli.command("render")
@click.argument("file_path", type=click.Path(exists=True, dir_okay=False))
@click.option("--pages", required=True, help="PDF pages such as 3 or 1,3-5.")
@click.option(
    "--output", "-o", required=True, type=click.Path(), help="PNG file or output directory."
)
@click.option("--dpi", type=click.IntRange(36, 600), default=150, show_default=True)
def render_cmd(file_path, pages, output, dpi):
    """Render PDF pages, including vector diagrams and equations, to PNG."""
    from .pdf_pages import render_pages

    try:
        for item in render_pages(file_path, pages, output, dpi):
            click.echo(item["path"])
    except Exception as exc:
        raise click.ClickException(friendly_error_message(exc, file_path)) from exc


@cli.group("cache")
def cache_cmd():
    """Inspect or clear Papyrus parse cache."""
    pass


@cli.group("config")
def config_cmd():
    """Inspect Papyrus runtime configuration."""
    pass


@config_cmd.command("show")
def config_show_cmd():
    """Show merged defaults from ~/.papyrus/config.toml."""
    from .settings import config_path

    path = config_path()
    payload = {
        "path": str(path),
        "exists": path.exists(),
        "defaults": load_config(),
    }
    click.echo(json.dumps(payload, ensure_ascii=False, indent=2))


@cache_cmd.command("info")
def cache_info_cmd():
    """Show cache location, entries, and size."""
    info = cache_info()
    click.echo(json.dumps(info, ensure_ascii=False, indent=2))


@cache_cmd.command("clear")
def cache_clear_cmd():
    """Delete all cached parse results."""
    info = clear_cache()
    secho(
        f"Cleared {info['entries']} cache entries from {info['cache_dir']}",
        fg="green",
    )


@cli.command("repair-shebang")
@click.option(
    "--venv",
    "venv_path",
    type=click.Path(file_okay=False, dir_okay=True),
    default=None,
    help="Virtualenv directory to repair (default: sys.prefix)",
)
def repair_shebang_cmd(venv_path: Optional[str]):
    """Repair stale Python shebangs in a moved virtual environment."""
    from .shebang import repair_shebangs

    info = repair_shebangs(venv_path or sys.prefix)
    secho(
        f"Checked {info['checked']} scripts, repaired {info['repaired']} in {info['venv']}",
        fg="green",
    )


@cli.command("mcp")
def run_mcp():
    """Run Papyrus as an MCP (Model Context Protocol) server."""
    try:
        from .mcp_server import run_mcp_server

        run_mcp_server()
    except ImportError:
        click.secho(
            "Error: MCP server requires additional dependencies",
            fg="red",
            err=True,
        )
        sys.exit(1)


@cli.command("setup")
@click.argument(
    "tool",
    type=click.Choice(
        ["all", "claude-code", "codex", "kimi", "agents-md"],
        case_sensitive=False,
    ),
    required=False,
)
@click.option(
    "--mcp",
    is_flag=True,
    help="Use MCP (Model Context Protocol) server instead of SKILL.md",
)
@click.option(
    "--skill-only", is_flag=True, help="Install one skill without editing policies or MCP."
)
def setup_tools(tool: Optional[str], mcp: bool, skill_only: bool):
    """Set up Papyrus configuration for AI tools.

    \b
    Examples:
        papyrus setup                  # Interactive menu
        papyrus setup all              # Set up all tools
        papyrus setup claude-code      # Set up only Claude Code
        papyrus setup codex --skill-only
        papyrus setup all --mcp        # Use MCP for all tools
    """
    from .config_manager import ConfigManager

    manager = ConfigManager()

    if skill_only:
        if mcp or tool not in ("codex", "claude-code", "kimi"):
            raise click.UsageError("--skill-only requires codex, claude-code or kimi without --mcp.")
        try:
            if not manager.setup_skill(tool):
                raise click.ClickException("Skill installation stopped. Check the existing files.")
        except (OSError, ValueError) as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(f"Papyrus skill ready. Restart {tool} to load it.")
        return

    if not tool:
        # Interactive menu
        tool = click.prompt(
            "Which tool to set up?",
            type=click.Choice(["all", "claude-code", "codex", "kimi", "agents-md"]),
            default="all",
        )

        if not mcp:
            mcp = click.confirm(
                "Use MCP (Model Context Protocol) server? (recommended)",
                default=True,
            )

    # Check if any existing configs are outdated
    outdated = manager.check_all_configs()
    if outdated:
        click.echo("")
        secho(
            "⚠️  Detected outdated templates (only selected tools will be updated):",
            fg="yellow",
            bold=True,
        )
        for name in outdated:
            click.echo(f"   - {name}")
        click.echo("")

    click.echo("")
    secho("🔧 Setting up Papyrus...", fg="cyan", bold=True)
    click.echo("")

    success_count = 0
    total_count = 0

    tools_to_setup = {
        "claude-code": lambda: manager.setup_claude_code(mcp_mode=mcp),
        "codex": lambda: manager.setup_codex(mcp_mode=mcp),
        "kimi": lambda: manager.setup_kimi(mcp_mode=mcp),
        "agents-md": lambda: manager.setup_agents_md(),
    }

    if tool == "all":
        for tool_name, setup_func in tools_to_setup.items():
            total_count += 1
            if setup_func():
                success_count += 1
    elif tool == "agents-md":
        total_count += 1
        if manager.setup_agents_md():
            success_count += 1
    else:
        total_count += 1
        if tools_to_setup[tool]():
            success_count += 1

    click.echo("")
    click.secho("=" * 60, fg="cyan")

    if success_count == total_count:
        secho("✅ Setup completed successfully!", fg="green", bold=True)
    else:
        secho(
            f"⚠️  Setup partially completed ({success_count}/{total_count})",
            fg="yellow",
            bold=True,
        )

    click.echo("")
    if success_count != total_count:
        raise click.exceptions.Exit(1)
    click.echo("Next steps:")
    click.echo("")

    if mcp:
        click.echo("Restart the selected client. It launches the configured stdio server.")
        click.echo("Test by asking the client to parse a PDF using parse_document.")
        click.echo("")
        secho("📚 See MCP_SETUP.md for detailed MCP configuration", fg="cyan")
    else:
        click.echo("1. Restart your AI tool (Claude Code, Codex, etc.)")
        click.echo("")
        click.echo("2. Ask your tool to read a document - it should automatically")
        click.echo("   know to use Papyrus")
        click.echo("")

    click.echo("")
    secho("💡 Tip: Run 'papyrus setup --help' to see all options", fg="cyan")
    click.echo("")


# Keep all PyMuPDF calls (including validation and metadata) in one thread
# at a time. Process workers each have their own lock and interpreter.
_pdf_lock = Lock()


def _parse_one_file(
    input_path: Path,
    output_path: Path,
    log_path: Path,
    output_format: str,
    force_heavy: bool,
    force_fast: bool,
    use_cache: Optional[bool],
    extract_images_flag: bool,
) -> tuple[str, bool]:
    """Parse a single file and save output/log. Returns (file_name, success)."""
    try:
        with _pdf_lock if input_path.suffix.lower() == ".pdf" else nullcontext():
            result = parse_document(
                str(input_path),
                output_format=output_format,
                force_heavy=force_heavy,
                force_fast=force_fast,
                use_cache=use_cache,
                extract_images_flag=extract_images_flag,
                image_dir=str(output_path.parent / f"{output_path.stem}_images"),
                image_reference_dir=str(output_path.parent),
                verbose=False,
            )

        with output_path.open("x", encoding="utf-8") as stream:
            stream.write(_output_text(result, output_format))
        return (input_path.name, True)
    except Exception as e:
        error_text = (
            f"Error parsing {input_path}:\n\n"
            f"{type(e).__name__}: {friendly_error_message(e, str(input_path))}\n\n"
        )
        error_text += traceback.format_exc()
        try:
            with log_path.open("x", encoding="utf-8") as log:
                log.write(error_text)
        except OSError as log_error:
            echo(f"{input_path}: {e}. Cannot write {log_path}: {log_error}", err=True)
        return (input_path.name, False)


@cli.command("batch")
@click.argument(
    "input_dir",
    type=click.Path(exists=True, file_okay=False, dir_okay=True, path_type=Path),
)
@click.option(
    "--output-dir",
    "-o",
    type=click.Path(path_type=Path),
    default=None,
    help="Output directory (default: ./papyrus-output)",
)
@click.option(
    "--format",
    "-f",
    type=click.Choice(["markdown", "json"]),
    default=None,
    help="Output format (markdown or json). Defaults to ~/.papyrus/config.toml or markdown.",
)
@click.option(
    "--workers",
    "-w",
    type=int,
    default=None,
    help="Number of parallel workers (default: CPU count or 4)",
)
@click.option(
    "--executor",
    type=click.Choice(["threads", "processes"]),
    default=None,
    help="Parallel executor for batch mode. Processes help CPU-heavy OCR workloads.",
)
@click.option(
    "--use-heavy",
    is_flag=True,
    default=None,
    help="Force use of heavy parser (marker with OCR)",
)
@click.option(
    "--use-fast",
    is_flag=True,
    default=None,
    help="Force use of fast parser (pymupdf4llm/markitdown)",
)
@click.option(
    "--recursive",
    "-r",
    is_flag=True,
    help="Recursively process subdirectories",
)
@click.option("--cache/--no-cache", default=None, help="Override cache policy for batch items.")
@click.option(
    "--on-conflict",
    type=click.Choice(["rename", "skip", "error"]),
    default="rename",
    show_default=True,
    help="Handle duplicate names and existing files without overwriting.",
)
@click.option(
    "--extract-images",
    is_flag=True,
    help="Extract embedded PDF/PPTX/DOCX images beside each parsed output",
)
def batch_cmd(
    input_dir: Path,
    output_dir: Optional[Path],
    format: Optional[str],
    workers: Optional[int],
    executor: Optional[str],
    use_heavy: bool,
    use_fast: bool,
    recursive: bool,
    cache: Optional[bool],
    on_conflict: str,
    extract_images: bool,
):
    """Batch parse all documents in a directory.

    Automatically discovers PDF, PPTX, DOCX, XLSX, HTML, Markdown, and text files.
    Parses them in parallel and writes outputs to the output directory.
    Errors are saved to individual .log files.

    \b
    Examples:
        papyrus batch ./lectures
        papyrus batch ./lectures -o ./output --workers 4
        papyrus batch ./lectures --use-fast -r
    """
    config = load_config()
    output_format = format or config["format"]
    executor_name = executor or config["batch_executor"]
    from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
    from .batch import discover, plan_outputs

    force_heavy, force_fast = _parser_flags(use_heavy, use_fast, config)
    input_dir = input_dir.resolve()
    output_dir = (output_dir or Path.cwd() / "papyrus-output").resolve()
    try:
        files = discover(input_dir, output_dir, recursive)
        if not files:
            raise click.ClickException("No supported documents found.")
        jobs, skipped = plan_outputs(
            files, input_dir, output_dir, output_format, on_conflict, extract_images
        )
        for path in skipped:
            echo(f"Skipped conflict: {path}", err=True)
        if skipped:
            echo(f"Skipped {len(skipped)} files", err=True)
        if not jobs:
            return
        for _, out, _ in jobs:
            out.parent.mkdir(parents=True, exist_ok=True)
    except (OSError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc

    # Determine workers
    if workers is None:
        workers = config.get("workers") or min(4, os.cpu_count() or 4)
    workers = max(1, workers)

    total = len(jobs)
    success_count = 0
    fail_count = 0

    secho(
        f"📦 Batch parsing {total} files with {workers} {executor_name} workers...",
        fg="cyan",
        bold=True,
        err=True,
    )
    click.echo("", err=True)

    executor_cls = ProcessPoolExecutor if executor_name == "processes" else ThreadPoolExecutor
    with executor_cls(max_workers=workers) as pool:
        future_to_file = {}
        for file_path, out_file, log_file in jobs:
            future = pool.submit(
                _parse_one_file,
                file_path,
                out_file,
                log_file,
                output_format,
                force_heavy,
                force_fast,
                cache,
                extract_images,
            )
            future_to_file[future] = (file_path, out_file, log_file)

        for future in as_completed(future_to_file):
            file_path, out_file, log_file = future_to_file[future]
            try:
                name, success = future.result()
            except Exception as exc:
                name, success = file_path.name, False
                echo(f"Worker failed for {file_path}: {exc}", err=True)

            if success:
                success_count += 1
                echo(
                    f"✅ [{success_count + fail_count}/{total}] {name} -> {out_file.relative_to(output_dir)}",
                    err=True,
                )
            else:
                fail_count += 1
                secho(
                    f"❌ [{success_count + fail_count}/{total}] {name} (see {log_file.name})",
                    fg="red",
                    err=True,
                )

    click.echo("", err=True)
    click.secho("=" * 60, fg="cyan", err=True)
    secho(
        f"📊 Done: {success_count} succeeded, {fail_count} failed out of {total}",
        fg="green" if fail_count == 0 else "yellow",
        bold=True,
        err=True,
    )
    secho(f"📁 Output directory: {output_dir}", fg="cyan", err=True)

    if fail_count > 0:
        sys.exit(1)


# Add the parse command to the group
cli.add_command(main, name="parse")
cli.add_command(batch_cmd, name="batch")


def run_cli():
    cli()


if __name__ == "__main__":
    run_cli()
