"""
Document parsing logic using Docling.
Future-proofed for OCR/Vision models.
"""
from typing import List, Dict, Any
from docling.document_converter import DocumentConverter

class DocumentParser:
    def __init__(self):
        # Initialize Docling converter.
        # By default, this uses TableFormer for deep-learning table layout parsing.
        self.converter = DocumentConverter()

    def _parse_markdown_tables(self, md_text: str) -> List[Dict[str, Any]]:
        """
        Parse all markdown tables from Docling's export_to_markdown() output.
        Handles continuation tables across multiple pages by remembering headers.
        """
        chunks = []
        lines = md_text.split('\n')
        current_table_lines = []
        last_known_headers = []  # ← carry headers into continuation tables
        current_heading = None

        for line in lines:
            stripped = line.strip()
            
            if stripped.startswith('#'):
                current_heading = stripped.lstrip('#').strip()
                
            if stripped.startswith('|') and '|' in stripped[1:]:
                current_table_lines.append(stripped)
            else:
                if current_table_lines:
                    rows, used_headers = self._extract_table_rows(
                        current_table_lines, last_known_headers, current_heading
                    )
                    if used_headers:
                        last_known_headers = used_headers  # remember for next table
                    chunks.extend(rows)
                    current_table_lines = []

        # Handle last table block if file ends without a blank line
        if current_table_lines:
            rows, _ = self._extract_table_rows(current_table_lines, last_known_headers, current_heading)
            chunks.extend(rows)

        return chunks

    def _extract_table_rows(self, table_lines, fallback_headers=None, heading=None):
        """
        Returns (chunks, headers_used).
        If no separator row found, uses fallback_headers (continuation table).
        """
        import re
        chunks = []

        # Find the separator row (|---|---|)
        separator_idx = None
        for i, line in enumerate(table_lines):
            cells = [c.strip() for c in line.split('|') if c.strip()]
            if cells and all(re.match(r'^:?-+:?$', c) for c in cells):
                separator_idx = i
                break

        if separator_idx is not None and separator_idx > 0:
            # Normal table: row above separator = headers, rows below = data
            headers = [h.strip() for h in table_lines[separator_idx - 1].split('|') if h.strip()]
            data_lines = table_lines[separator_idx + 1:]
        elif fallback_headers:
            # Continuation table: no separator found, reuse last known headers
            headers = fallback_headers
            data_lines = table_lines   # all lines are data rows
        else:
            # No headers and no fallback — skip this block
            return chunks, None

        for line in data_lines:
            cells = [c.strip() for c in line.split('|') if c.strip()]
            if not cells:
                continue

            row_dict = {}
            for i, header in enumerate(headers):
                if i >= len(cells):
                    break
                if 'professional summary' in header.lower():
                    continue
                row_dict[header] = cells[i]

            if row_dict:
                if heading:
                    row_dict["TOPIC"] = heading
                chunks.append({
                    "content_type": "table_row",
                    "content_json": row_dict
                })

        return chunks, headers

    def parse_document(self, file_path: str) -> List[Dict[str, Any]]:
        """
        Extract tables and text from a document via Docling.
        Tables are extracted via markdown (guaranteed correct header detection).
        """
        try:
            print(f"Starting Docling conversion for: {file_path}")
            conversion_result = self.converter.convert(file_path)
            doc = conversion_result.document
        except Exception as e:
            print(f"Failed to parse document: {e}")
            return []

        chunks = []
        table_values = set()

        # 1. Extract tables first via markdown — avoids all export_to_dataframe() header bugs
        try:
            md_text = doc.export_to_markdown()
            table_chunks = self._parse_markdown_tables(md_text)
            chunks.extend(table_chunks)
            print(f"Extracted {len(table_chunks)} table row chunks.")
            
            # Build a set of all headers and cell values to filter out from texts
            for row in table_chunks:
                for k, v in row["content_json"].items():
                    table_values.add(str(k).strip())
                    table_values.add(str(v).strip())
        except Exception as e:
            print(f"Failed to extract tables from markdown: {e}")

        # 2. Extract text paragraphs (Filter out precise table cells instead of using length)
        for text_item in doc.texts:
            text_content = text_item.text.strip()
            if not text_content or "professional summary" in text_content.lower():
                continue
            
            # If this exact string is a table cell or header, it's a Docling leak. Skip it.
            if text_content in table_values:
                continue
                
            chunks.append({
                "content_type": "text",
                "content_json": {"text": text_content}
            })

        print(f"Total chunks extracted: {len(chunks)}")
        return chunks
    
        # """
        # Extract tables natively as JSON arrays and text paragraphs.
        # Returns a list of parsed elements containing content_type and content_json.
        # """
        # try:
        #     print(f"Starting Docling conversion for: {file_path}")
        #     conversion_result = self.converter.convert(file_path)
        #     doc = conversion_result.document
        # except Exception as e:
        #     print(f"Failed to parse document: {e}")
        #     return []

        # chunks = []

        # # Extract standard text elements
        # for text_item in doc.texts:
        #     text_content = text_item.text.strip()
        #     if text_content and "professional summary" not in text_content.lower():
        #         chunks.append({
        #             "content_type": "text",
        #             "content_json": {"text": text_content}
        #         })
                
        # # Extract tables natively
        # for table_item in doc.tables:
        #     try:
        #         # Export the detected table grid to a pandas DataFrame (pass doc to avoid deprecation warnings)
        #         df = table_item.export_to_dataframe(doc)
                
        #         # Convert the dataframe directly into a list of JSON rows
        #         table_rows = df.to_dict(orient="records")
                
        #         if table_rows:
        #             import re
        #             email_regex = r'\s*([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})'
                    
        #             # Save EACH ROW as its own separate chunk!
        #             for row in table_rows:
        #                 filtered_row = {}
        #                 extracted_email = None
                        
        #                 for k, v in row.items():
        #                     # Exclude any column containing 'professional summary' (case-insensitive)
        #                     if 'professional summary' in str(k).lower():
        #                         continue
                                
        #                     if isinstance(v, str):
        #                         # Detect if Docling merged an email into this cell
        #                         match = re.search(email_regex, v)
        #                         if match:
        #                             extracted_email = match.group(1)
        #                             # Clean the email out of the original value
        #                             v = v.replace(match.group(0), '').strip()
                            
        #                     filtered_row[k] = v
                            
        #                 if extracted_email:
        #                     filtered_row['EXTRACTED_EMAIL'] = extracted_email
                            
        #                 if filtered_row:
        #                     chunks.append({
        #                         "content_type": "table_row",
        #                         "content_json": filtered_row
        #                     })
        #     except Exception as e:
        #         print(f"Failed to process a table: {e}")

        # return chunks
