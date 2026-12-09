import base64
import binascii
import csv
import io
import json
import math
import xml.etree.ElementTree as ET

from .engine_common import Tool, choice, read_text

try:
    import yaml
except ImportError:
    yaml = None

STRUCTURED = ("json", "xml", "csv", "tsv", *(("yaml",) if yaml else ()))
FORMATS = (*STRUCTURED, "base64")
ENCODING = choice("encoding", "Source encoding", ("utf-8-sig", "utf-16", "latin-1"), "utf-8-sig")
DELIMITER = choice("delimiter", "CSV delimiter", (",", ";", "|"), ",")
MAX_ROWS = 50000
MAX_COLUMNS = 256


def check_value(value, depth=0):
    if depth > 50:
        raise ValueError("The data is nested too deeply.")
    if isinstance(value, list):
        for item in value:
            check_value(item, depth + 1)
    elif isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("Object keys must be strings.")
            check_value(item, depth + 1)
    elif type(value) not in (str, bool, int, float, type(None)) or type(value) is float and not math.isfinite(value):
        raise ValueError("The source contains values outside the supported JSON data model.")
    return value


def parse_xml(data):
    upper = data.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ValueError("XML declarations for document types and entities are unsupported.")
    root = ET.fromstring(data.lstrip())

    def convert(node, depth=0):
        if depth > 50:
            raise ValueError("The XML is nested too deeply.")
        return {"tag": node.tag, "attributes": node.attrib, "text": node.text or "",
                "tail": node.tail or "", "children": [convert(child, depth + 1) for child in node]}

    return convert(root)


def read_csv(data, delimiter):
    reader = csv.reader(io.StringIO(data, newline=""), delimiter=delimiter, strict=True)
    headers = next(reader, [])
    if not headers or len(headers) > MAX_COLUMNS or len(set(headers)) != len(headers) or "" in headers:
        raise ValueError("Delimited data needs a header with unique, nonempty column names.")
    records = []
    for row in reader:
        if len(records) >= MAX_ROWS or len(row) != len(headers):
            raise ValueError("Delimited data exceeds the row limit or contains an uneven row.")
        records.append(dict(zip(headers, row)))
    return headers, records


def read_data(data, format, delimiter=","):
    try:
        if format == "json":
            return check_value(json.loads(data))
        if format == "yaml":
            unsafe = (yaml.tokens.AliasToken, yaml.tokens.AnchorToken, yaml.tokens.TagToken)
            if any(isinstance(token, unsafe) for token in yaml.scan(data)):
                raise ValueError("YAML anchors, aliases and explicit tags are unsupported.")
            return check_value(yaml.safe_load(data))
        if format == "xml":
            return parse_xml(data)
        if format in ("csv", "tsv"):
            return read_csv(data, "\t" if format == "tsv" else delimiter)[1]
        return check_value(json.loads(base64.b64decode("".join(data.split()), validate=True).decode("utf-8")))
    except (ET.ParseError, json.JSONDecodeError, binascii.Error, UnicodeError, csv.Error, RecursionError):
        raise ValueError("The source data is not valid for the chosen format.") from None
    except Exception as error:
        if yaml is not None and isinstance(error, yaml.YAMLError):
            raise ValueError("The YAML syntax is invalid.") from None
        raise


def csv_cell(value):
    if isinstance(value, str):
        if value.lstrip("\t\r\n ").startswith(("=", "+", "-", "@")):
            return "'" + value
        return value
    if type(value) in (int, float):
        return value
    if value is None:
        return ""
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def table_records(value):
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ValueError("A table output requires an object or a list of objects.")
    headers = list(dict.fromkeys(key for row in value for key in row))
    if not headers or "" in headers or len(headers) > MAX_COLUMNS or len(value) > MAX_ROWS:
        raise ValueError("The data does not fit the supported table shape or row and column limits.")
    return headers, value


def write_csv(target, headers, records, delimiter):
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter, lineterminator="\n")
        writer.writerow([csv_cell(header) for header in headers])
        writer.writerows([csv_cell(record.get(header)) for header in headers] for record in records)


def write_data(value, output, target, delimiter=","):
    if output == "json":
        target.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    elif output == "yaml":
        target.write_text(yaml.safe_dump(value, sort_keys=False, allow_unicode=True), encoding="utf-8")
    elif output == "xml":
        def append(parent, entry, name=None):
            if isinstance(entry, dict):
                node = ET.SubElement(parent, "object")
                for key, item in entry.items():
                    append(node, item, key)
            elif isinstance(entry, list):
                node = ET.SubElement(parent, "array")
                for item in entry:
                    append(node, item)
            else:
                node = ET.SubElement(parent, "value", {"type": type(entry).__name__})
                node.text = entry if isinstance(entry, str) else json.dumps(entry)
            if name is not None:
                node.set("key", name)
        root = ET.Element("data")
        append(root, value)
        payload = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        try:
            ET.fromstring(payload)
        except ET.ParseError:
            raise ValueError("Some values contain characters that XML does not allow.") from None
        target.write_bytes(payload)
    elif output in ("csv", "tsv"):
        headers, records = table_records(value)
        write_csv(target, headers, records, "\t" if output == "tsv" else delimiter)
    elif output == "base64":
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        target.write_bytes(base64.b64encode(encoded))


def transform(sources, formats, output, options, target):
    delimiter = options.get("delimiter", ",")
    data = read_text(sources[0], options.get("encoding", "utf-8-sig"))
    value = read_data(data, formats[0], delimiter)
    write_data(value, output, target, delimiter)


def validate_data(sources, formats, output, options, target):
    read_data(read_text(sources[0], options["encoding"]), formats[0], options["delimiter"])
    target.write_text(json.dumps({"valid": True, "format": formats[0]}, indent=2), encoding="utf-8")


def tools():
    return (
        Tool("convert-data", "Convert data", "Transform structured data into another format.", "Data",
             FORMATS, FORMATS, transform, (ENCODING, DELIMITER),
             limitations="CSV and TSV require tabular objects. XML is mapped to a generic data schema. Base64 stores UTF-8 JSON. Formula-like CSV cells are escaped."),
        Tool("format-data", "Format data", "Normalize structured data and save it in a readable layout.", "Data",
             STRUCTURED, STRUCTURED, transform, (ENCODING, DELIMITER)),
        Tool("validate-data", "Validate data", "Check structured data syntax and download a validation report.", "Data",
             FORMATS, ("json",), validate_data, (ENCODING, DELIMITER)),
    )
