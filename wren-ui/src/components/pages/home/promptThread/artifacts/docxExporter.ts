/**
 * Zero-dependency client-side OOXML (.docx) generator.
 * Produces a valid PKZIP archive containing [Content_Types].xml, _rels/.rels,
 * and word/document.xml so Microsoft Word (macOS/Windows), Pages, and LibreOffice
 * open the exported file natively without warnings.
 */

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let k = 0; k < 8; k++) {
      c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    }
    table[i] = c >>> 0;
  }
  return table;
})();

function crc32(bytes: Uint8Array): number {
  let crc = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) {
    crc = CRC_TABLE[(crc ^ bytes[i]) & 0xff] ^ (crc >>> 8);
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function createZip(files: Array<{ name: string; data: Uint8Array }>): Uint8Array {
  const encoder = new TextEncoder();
  const localParts: Uint8Array[] = [];
  const centralParts: Uint8Array[] = [];
  let offset = 0;

  for (const file of files) {
    const nameBytes = encoder.encode(file.name);
    const crc = crc32(file.data);
    const size = file.data.length;

    // Local file header (30 bytes + filename)
    const local = new Uint8Array(30 + nameBytes.length);
    const lv = new DataView(local.buffer);
    lv.setUint32(0, 0x04034b50, true); // Local file header signature
    lv.setUint16(4, 20, true); // Version needed to extract (2.0)
    lv.setUint16(6, 0x0800, true); // UTF-8 filename flag
    lv.setUint16(8, 0, true); // Compression method: 0 (STORE)
    lv.setUint16(10, 0, true); // Mod time
    lv.setUint16(12, 0x5421, true); // Mod date
    lv.setUint32(14, crc, true);
    lv.setUint32(18, size, true);
    lv.setUint32(22, size, true);
    lv.setUint16(26, nameBytes.length, true);
    lv.setUint16(28, 0, true); // Extra field len
    local.set(nameBytes, 30);

    localParts.push(local, file.data);

    // Central directory header (46 bytes + filename)
    const central = new Uint8Array(46 + nameBytes.length);
    const cv = new DataView(central.buffer);
    cv.setUint32(0, 0x02014b50, true); // Central directory signature
    cv.setUint16(4, 20, true); // Version made by
    cv.setUint16(6, 20, true); // Version needed
    cv.setUint16(8, 0x0800, true); // UTF-8 flag
    cv.setUint16(10, 0, true); // Compression: STORE
    cv.setUint16(12, 0, true);
    cv.setUint16(14, 0x5421, true);
    cv.setUint32(16, crc, true);
    cv.setUint32(20, size, true);
    cv.setUint32(24, size, true);
    cv.setUint16(28, nameBytes.length, true);
    cv.setUint16(30, 0, true);
    cv.setUint16(32, 0, true);
    cv.setUint16(34, 0, true);
    cv.setUint16(36, 0, true);
    cv.setUint32(38, 0, true);
    cv.setUint32(42, offset, true);
    central.set(nameBytes, 46);

    centralParts.push(central);
    offset += local.length + size;
  }

  const centralSize = centralParts.reduce((sum, p) => sum + p.length, 0);
  const eocd = new Uint8Array(22);
  const ev = new DataView(eocd.buffer);
  ev.setUint32(0, 0x06054b50, true); // End of central directory signature
  ev.setUint16(4, 0, true);
  ev.setUint16(6, 0, true);
  ev.setUint16(8, files.length, true);
  ev.setUint16(10, files.length, true);
  ev.setUint32(12, centralSize, true);
  ev.setUint32(16, offset, true);
  ev.setUint16(20, 0, true);

  const totalLen = offset + centralSize + eocd.length;
  const out = new Uint8Array(totalLen);
  let pos = 0;
  for (const part of [...localParts, ...centralParts, eocd]) {
    out.set(part, pos);
    pos += part.length;
  }
  return out;
}

function escapeXml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

function renderInlineRuns(
  text: string,
  baseSizeHalfPt = 22,
  forceBold = false,
  colorHex?: string,
): string {
  // Split by **bold** or `code`
  const tokens = text.split(/(\*\*.*?\*\*|`[^`]+`)/g).filter(Boolean);
  if (tokens.length === 0) {
    return `<w:r><w:rPr><w:sz w:val="${baseSizeHalfPt}"/></w:rPr><w:t xml:space="preserve"></w:t></w:r>`;
  }

  return tokens
    .map((tok) => {
      let content = tok;
      let bold = forceBold;
      let isCode = false;
      if (tok.startsWith('**') && tok.endsWith('**') && tok.length > 4) {
        content = tok.slice(2, -2);
        bold = true;
      } else if (tok.startsWith('`') && tok.endsWith('`') && tok.length > 2) {
        content = tok.slice(1, -1);
        isCode = true;
      }

      const rPrParts = [
        `<w:rFonts w:ascii="${isCode ? 'Consolas' : 'Calibri'}" w:hAnsi="${isCode ? 'Consolas' : 'Calibri'}"/>`,
        `<w:sz w:val="${baseSizeHalfPt}"/>`,
        `<w:szCs w:val="${baseSizeHalfPt}"/>`,
      ];
      if (bold) rPrParts.push('<w:b/>');
      if (colorHex) rPrParts.push(`<w:color w:val="${colorHex}"/>`);

      return `<w:r><w:rPr>${rPrParts.join('')}</w:rPr><w:t xml:space="preserve">${escapeXml(
        content,
      )}</w:t></w:r>`;
    })
    .join('');
}

function makeParagraph(
  text: string,
  opts: {
    sizeHalfPt?: number;
    bold?: boolean;
    color?: string;
    spaceBefore?: number;
    spaceAfter?: number;
    indentLeft?: number;
  } = {},
): string {
  const {
    sizeHalfPt = 22,
    bold = false,
    color,
    spaceBefore = 60,
    spaceAfter = 100,
    indentLeft = 0,
  } = opts;
  const indXml = indentLeft > 0 ? `<w:ind w:left="${indentLeft}"/>` : '';
  return `<w:p><w:pPr><w:spacing w:before="${spaceBefore}" w:after="${spaceAfter}"/>${indXml}</w:pPr>${renderInlineRuns(
    text,
    sizeHalfPt,
    bold,
    color,
  )}</w:p>`;
}

function makeTable(rows: string[][]): string {
  if (rows.length === 0) return '';
  const trXml = rows
    .map((cells, rIdx) => {
      const isHeader = rIdx === 0;
      const tcXml = cells
        .map((cell) => {
          const shd = isHeader ? '<w:shd w:val="clear" w:color="auto" w:fill="EBF1F8"/>' : '';
          return `<w:tc><w:tcPr>${shd}<w:tcMar><w:top w:w="80" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/><w:left w:w="120" w:type="dxa"/><w:right w:w="120" w:type="dxa"/></w:tcMar></w:tcPr>${makeParagraph(
            cell.trim(),
            { sizeHalfPt: 20, bold: isHeader, spaceBefore: 20, spaceAfter: 20 },
          )}</w:tc>`;
        })
        .join('');
      return `<w:tr>${tcXml}</w:tr>`;
    })
    .join('');

  return `<w:tbl><w:tblPr><w:tblW w:w="9000" w:type="dxa"/><w:tblBorders><w:top w:val="single" w:sz="4" w:space="0" w:color="CCCCCC"/><w:bottom w:val="single" w:sz="4" w:space="0" w:color="CCCCCC"/><w:left w:val="single" w:sz="4" w:space="0" w:color="CCCCCC"/><w:right w:val="single" w:sz="4" w:space="0" w:color="CCCCCC"/><w:insideH w:val="single" w:sz="4" w:space="0" w:color="E0E0E0"/><w:insideV w:val="single" w:sz="4" w:space="0" w:color="E0E0E0"/></w:tblBorders></w:tblPr>${trXml}</w:tbl>`;
}

function markdownToDocumentXml(markdown: string): string {
  const lines = markdown.replace(/\r\n/g, '\n').split('\n');
  const bodyBlocks: string[] = [];

  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i++;
      continue;
    }

    // Markdown table block
    if (trimmed.startsWith('|') && trimmed.endsWith('|')) {
      const tableRows: string[][] = [];
      while (i < lines.length && lines[i].trim().startsWith('|')) {
        const rowLine = lines[i].trim();
        // Skip separator row like | --- | --- |
        if (!/^\|[\s:-]+\|$/.test(rowLine.replace(/\|/g, '|').replace(/[^|\s:-]/g, 'x')) || !rowLine.includes('---')) {
          const cells = rowLine
            .slice(1, rowLine.endsWith('|') ? -1 : undefined)
            .split('|')
            .map((c) => c.trim());
          tableRows.push(cells);
        }
        i++;
      }
      if (tableRows.length > 0) {
        bodyBlocks.push(makeTable(tableRows));
      }
      continue;
    }

    if (trimmed.startsWith('# ')) {
      bodyBlocks.push(
        makeParagraph(trimmed.slice(2), {
          sizeHalfPt: 36,
          bold: true,
          color: '1F4E79',
          spaceBefore: 200,
          spaceAfter: 140,
        }),
      );
    } else if (trimmed.startsWith('## ')) {
      bodyBlocks.push(
        makeParagraph(trimmed.slice(3), {
          sizeHalfPt: 28,
          bold: true,
          color: '2E75B6',
          spaceBefore: 180,
          spaceAfter: 100,
        }),
      );
    } else if (trimmed.startsWith('### ')) {
      bodyBlocks.push(
        makeParagraph(trimmed.slice(4), {
          sizeHalfPt: 24,
          bold: true,
          color: '404040',
          spaceBefore: 140,
          spaceAfter: 80,
        }),
      );
    } else if (trimmed.startsWith('> ')) {
      bodyBlocks.push(
        makeParagraph(trimmed.slice(2), {
          sizeHalfPt: 22,
          color: '333333',
          indentLeft: 360,
          spaceBefore: 80,
          spaceAfter: 100,
        }),
      );
    } else if (/^[-*] \[[ xX]\] /.test(trimmed)) {
      const checked = /^[-*] \[[xX]\] /.test(trimmed);
      const label = trimmed.replace(/^[-*] \[[ xX]\] /, '');
      bodyBlocks.push(
        makeParagraph(`${checked ? '☑' : '☐'} ${label}`, {
          indentLeft: 360,
          spaceBefore: 40,
          spaceAfter: 60,
        }),
      );
    } else if (/^[-*] /.test(trimmed)) {
      bodyBlocks.push(
        makeParagraph(`• ${trimmed.slice(2)}`, {
          indentLeft: 360,
          spaceBefore: 40,
          spaceAfter: 60,
        }),
      );
    } else if (/^\d+\. /.test(trimmed)) {
      bodyBlocks.push(
        makeParagraph(trimmed, {
          indentLeft: 360,
          spaceBefore: 40,
          spaceAfter: 60,
        }),
      );
    } else {
      bodyBlocks.push(makeParagraph(trimmed));
    }

    i++;
  }

  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    ${bodyBlocks.join('\n    ')}
    <w:sectPr>
      <w:pgSz w:w="11906" w:h="16838"/>
      <w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="708" w:footer="708" w:gutter="0"/>
    </w:sectPr>
  </w:body>
</w:document>`;
}

export function buildDocxBlob(markdown: string): Blob {
  const encoder = new TextEncoder();

  const contentTypesXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>`;

  const relsXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>`;

  const documentXml = markdownToDocumentXml(markdown);

  const zipBytes = createZip([
    { name: '[Content_Types].xml', data: encoder.encode(contentTypesXml) },
    { name: '_rels/.rels', data: encoder.encode(relsXml) },
    { name: 'word/document.xml', data: encoder.encode(documentXml) },
  ]);

  return new Blob([zipBytes], {
    type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  });
}
