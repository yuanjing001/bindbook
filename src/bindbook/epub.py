"""Minimal EPUB 2.0.1 writer (NCX TOC + EPUB3 nav for maximum reader support)."""

from __future__ import annotations

import hashlib
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

MIMETYPE = "application/epub+zip"
CONTAINER_XML = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""


@dataclass
class EpubBuilder:
    """Assemble an EPUB file from chapters, images and metadata."""

    title: str
    author: str = ""
    language: str = "zh-CN"
    identifier: str = ""
    publisher: str = ""
    description: str = ""
    css: str = ""
    chapters: list[tuple[str, str]] = field(default_factory=list)
    chapter_groups: list[str | None] = field(default_factory=list)
    images: list[tuple[str, str, Path]] = field(default_factory=list)
    cover: tuple[str, str, Path] | None = None  # (filename, media_type, path)

    def __post_init__(self) -> None:
        if not self.identifier:
            seed = f"{self.title}|{self.author}|{uuid.uuid4()}"
            digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()
            self.identifier = (
                f"urn:uuid:{digest[:8]}-{digest[8:12]}-{digest[12:16]}-"
                f"{digest[16:20]}-{digest[20:32]}"
            )

    def add_chapter(self, title: str, xhtml: str, group: str | None = None) -> None:
        self.chapters.append((title, xhtml))
        self.chapter_groups.append(group)

    def add_image(self, path: Path, media_type: str, filename: str | None = None) -> str:
        name = filename or path.name
        self.images.append((name, media_type, path))
        return name

    # -- package parts -------------------------------------------------

    def _content_opf(self) -> str:
        modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        manifest = [
            '    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
            '    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
            '    <item id="css" href="style.css" media-type="text/css"/>',
        ]
        spine = []
        for index in range(1, len(self.chapters) + 1):
            item_id = f"ch{index:03d}"
            manifest.append(
                f'    <item id="{item_id}" href="text/ch{index:03d}.xhtml" '
                'media-type="application/xhtml+xml"/>'
            )
            spine.append(f'    <itemref idref="{item_id}"/>')
        for index, (_, media_type, _) in enumerate(self.images, start=1):
            manifest.append(
                f'    <item id="img{index:03d}" href="images/{self.images[index - 1][0]}" '
                f'media-type="{media_type}"/>'
            )
        if self.cover:
            cover_name, cover_media, _ = self.cover
            manifest.append(
                f'    <item id="cover-image" href="images/{cover_name}" '
                f'media-type="{cover_media}" properties="cover-image"/>'
            )

        metadata = [
            '    <dc:identifier id="BookId">' + escape(self.identifier) + "</dc:identifier>",
            "    <dc:title>" + escape(self.title) + "</dc:title>",
            "    <dc:language>" + escape(self.language) + "</dc:language>",
            f'    <meta property="dcterms:modified">{modified}</meta>',
        ]
        if self.author:
            metadata.append(
                '    <dc:creator opf:role="aut" opf:file-as="' + escape(self.author) + '">'
                + escape(self.author)
                + "</dc:creator>"
            )
        if self.publisher:
            metadata.append("    <dc:publisher>" + escape(self.publisher) + "</dc:publisher>")
        if self.description:
            metadata.append("    <dc:description>" + escape(self.description) + "</dc:description>")
        if self.cover:
            metadata.append('    <meta name="cover" content="cover-image"/>')

        guide = ""
        if self.cover:
            guide = (
                "  <guide>\n"
                '    <reference type="cover" title="Cover" href="text/ch001.xhtml"/>\n'
                "  </guide>\n"
            )

        return (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="BookId">\n'
            '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:opf="http://www.idpf.org/2007/opf" '
            'xmlns:dcterms="http://purl.org/dc/terms/">\n'
            + "\n".join(metadata)
            + "\n  </metadata>\n"
            "  <manifest>\n"
            + "\n".join(manifest)
            + "\n  </manifest>\n"
            '  <spine toc="ncx">\n'
            + "\n".join(spine)
            + "\n  </spine>\n"
            + guide
            + "</package>\n"
        )

    def _nav_points(self) -> list[str]:
        """Build the TOC entries, nesting chapters under their group."""
        groups = list(self.chapter_groups)
        has_groups = any(group for group in groups)
        if not has_groups:
            return [
                f"""    <navPoint id="nav{index:03d}" playOrder="{index}">
      <navLabel><text>{escape(title or "章节")}</text></navLabel>
      <content src="text/ch{index:03d}.xhtml"/>
    </navPoint>"""
                for index, (title, _) in enumerate(self.chapters, start=1)
            ]

        points: list[str] = []
        order = 0
        index = 0
        total = len(self.chapters)
        while index < total:
            group = groups[index]
            if not group:
                order += 1
                title = self.chapters[index][0]
                points.append(
                    f"""    <navPoint id="nav{order:03d}" playOrder="{order}">
      <navLabel><text>{escape(title or "章节")}</text></navLabel>
      <content src="text/ch{index + 1:03d}.xhtml"/>
    </navPoint>"""
                )
                index += 1
                continue

            order += 1
            children = []
            while index < total and groups[index] == group:
                order += 1
                child_title = self.chapters[index][0]
                children.append(
                    f"""      <navPoint id="nav{order:03d}" playOrder="{order}">
        <navLabel><text>{escape(child_title or "章节")}</text></navLabel>
        <content src="text/ch{index + 1:03d}.xhtml"/>
      </navPoint>"""
                )
                index += 1
            points.append(
                f"""    <navPoint id="nav{order - len(children):03d}" playOrder="{order - len(children)}">
      <navLabel><text>{escape(group)}</text></navLabel>
      {chr(10).join(children)}
    </navPoint>"""
            )
        return points

    def _toc_ncx(self) -> str:
        points = self._nav_points()
        return (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
            "  <head>\n"
            '    <meta name="dtb:uid" content=' + quoteattr(self.identifier) + "/>\n"
            '    <meta name="dtb:depth" content="1"/>\n'
            "  </head>\n"
            "  <docTitle><text>" + escape(self.title) + "</text></docTitle>\n"
            "  <navMap>\n" + "\n".join(points) + "\n  </navMap>\n"
            "</ncx>\n"
        )

    def _nav_xhtml(self) -> str:
        groups = list(self.chapter_groups)
        items: list[str] = []
        if any(groups):
            index = 0
            total = len(self.chapters)
            while index < total:
                group = groups[index]
                if not group:
                    items.append(
                        f'        <li><a href="text/ch{index + 1:03d}.xhtml">'
                        f"{escape(self.chapters[index][0] or '章节')}</a></li>"
                    )
                    index += 1
                    continue
                children = []
                while index < total and groups[index] == group:
                    children.append(
                        f'            <li><a href="text/ch{index + 1:03d}.xhtml">'
                        f"{escape(self.chapters[index][0] or '章节')}</a></li>"
                    )
                    index += 1
                items.append(
                    f"        <li><span>{escape(group)}</span>\n"
                    f"          <ol>\n" + "\n".join(children) + "\n          </ol>\n        </li>"
                )
        else:
            for index, (title, _) in enumerate(self.chapters, start=1):
                items.append(
                    f'        <li><a href="text/ch{index:03d}.xhtml">'
                    f"{escape(title or '章节')}</a></li>"
                )
        return (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">\n'
            "<head><title>" + escape(self.title) + "</title></head>\n"
            "<body>\n"
            '  <nav epub:type="toc" id="toc">\n'
            "    <h1>目录</h1>\n"
            "    <ol>\n" + "\n".join(items) + "\n    </ol>\n"
            "  </nav>\n"
            "</body>\n"
            "</html>\n"
        )

    # -- output ---------------------------------------------------------

    def save(self, path: Path) -> Path:
        """Write the EPUB to disk; the mimetype entry must come first."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(
                zipfile.ZipInfo("mimetype"),
                MIMETYPE,
                compress_type=zipfile.ZIP_STORED,
            )
            archive.writestr("META-INF/container.xml", CONTAINER_XML)
            archive.writestr("OEBPS/content.opf", self._content_opf())
            archive.writestr("OEBPS/toc.ncx", self._toc_ncx())
            archive.writestr("OEBPS/nav.xhtml", self._nav_xhtml())
            archive.writestr("OEBPS/style.css", self.css.encode("utf-8"))
            for index, (_, xhtml) in enumerate(self.chapters, start=1):
                archive.writestr(f"OEBPS/text/ch{index:03d}.xhtml", xhtml.encode("utf-8"))
            for filename, _, source in self.images:
                archive.write(source, f"OEBPS/images/{filename}")
            if self.cover:
                cover_name, _, cover_path = self.cover
                archive.write(cover_path, f"OEBPS/images/{cover_name}")
        return path
