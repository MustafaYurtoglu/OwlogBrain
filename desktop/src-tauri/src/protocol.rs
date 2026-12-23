//! Content-Length framed JSON-RPC 2.0 protocol helpers with strict bounds.

use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::io::{BufRead, Write};

pub const PROTOCOL_VERSION: &str = "1.0";
pub const MAX_HEADER_BYTES: usize = 4096;
pub const MAX_HEADER_LINES: usize = 16;
pub const MAX_REQUEST_BYTES: usize = 1_048_576; // 1 MiB
pub const MAX_RESPONSE_BYTES: usize = 4_194_304; // 4 MiB

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ProtocolError {
    Eof,
    InvalidFrame(String),
    FrameTooLarge { size: usize, limit: usize },
    InvalidUtf8,
    InvalidJson(String),
    Io(String),
}

impl std::fmt::Display for ProtocolError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            ProtocolError::Eof => write!(f, "Worker pipe closed unexpectedly (EOF)."),
            ProtocolError::InvalidFrame(msg) => write!(f, "Invalid RPC frame: {msg}"),
            ProtocolError::FrameTooLarge { size, limit } => {
                write!(f, "RPC frame size {size} exceeds limit of {limit} bytes.")
            }
            ProtocolError::InvalidUtf8 => write!(f, "RPC response payload is not valid UTF-8."),
            ProtocolError::InvalidJson(msg) => write!(f, "Invalid JSON-RPC payload: {msg}"),
            ProtocolError::Io(msg) => write!(f, "RPC pipe I/O error: {msg}"),
        }
    }
}

#[derive(Debug, Serialize)]
pub struct JsonRpcRequest<'a, P: Serialize> {
    pub jsonrpc: &'static str,
    pub id: u64,
    pub method: &'a str,
    pub params: P,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct JsonRpcErrorObject {
    pub code: i64,
    pub message: String,
    #[serde(default)]
    #[allow(dead_code)]
    pub data: Option<Value>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct JsonRpcResponse {
    pub jsonrpc: String,
    pub id: Option<Value>,
    #[serde(default)]
    pub result: Option<Value>,
    #[serde(default)]
    pub error: Option<JsonRpcErrorObject>,
}

/// Encode and write one Content-Length framed JSON-RPC 2.0 request.
pub fn write_request<W: Write, P: Serialize>(
    writer: &mut W,
    id: u64,
    method: &str,
    params: P,
) -> Result<(), ProtocolError> {
    let req = JsonRpcRequest {
        jsonrpc: "2.0",
        id,
        method,
        params,
    };
    let body = serde_json::to_vec(&req).map_err(|e| ProtocolError::InvalidJson(e.to_string()))?;
    if body.len() > MAX_REQUEST_BYTES {
        return Err(ProtocolError::FrameTooLarge {
            size: body.len(),
            limit: MAX_REQUEST_BYTES,
        });
    }
    let header = format!("Content-Length: {}\r\n\r\n", body.len());
    writer
        .write_all(header.as_bytes())
        .map_err(|e| ProtocolError::Io(e.to_string()))?;
    writer
        .write_all(&body)
        .map_err(|e| ProtocolError::Io(e.to_string()))?;
    writer.flush().map_err(|e| ProtocolError::Io(e.to_string()))?;
    Ok(())
}

/// Read and decode one strictly bounded Content-Length framed JSON-RPC 2.0 response.
pub fn read_response<R: BufRead>(reader: &mut R) -> Result<JsonRpcResponse, ProtocolError> {
    let raw = read_frame_bytes(reader, MAX_RESPONSE_BYTES)?;
    let text = std::str::from_utf8(&raw).map_err(|_| ProtocolError::InvalidUtf8)?;
    let parsed: JsonRpcResponse =
        serde_json::from_str(text).map_err(|e| ProtocolError::InvalidJson(e.to_string()))?;
    if parsed.jsonrpc != "2.0" {
        return Err(ProtocolError::InvalidJson(
            "Response jsonrpc field must be '2.0'.".to_string(),
        ));
    }
    if parsed.result.is_some() && parsed.error.is_some() {
        return Err(ProtocolError::InvalidJson(
            "Response cannot contain both result and error.".to_string(),
        ));
    }
    if parsed.result.is_none() && parsed.error.is_none() {
        return Err(ProtocolError::InvalidJson(
            "Response must contain either result or error.".to_string(),
        ));
    }
    Ok(parsed)
}

pub fn read_frame_bytes<R: BufRead>(
    reader: &mut R,
    max_body_bytes: usize,
) -> Result<Vec<u8>, ProtocolError> {
    let mut header_bytes = 0usize;
    let mut header_lines = 0usize;
    let mut content_length: Option<usize> = None;
    let mut saw_content_type = false;

    loop {
        let mut line_buf = Vec::new();
        let n = read_line_bounded(reader, &mut line_buf, MAX_HEADER_BYTES - header_bytes)?;
        if n == 0 {
            if header_lines == 0 {
                return Err(ProtocolError::Eof);
            }
            return Err(ProtocolError::InvalidFrame(
                "Unexpected EOF while reading frame headers.".to_string(),
            ));
        }
        header_bytes += n;
        if line_buf == b"\r\n" || line_buf == b"\n" {
            break;
        }
        header_lines += 1;
        if header_lines > MAX_HEADER_LINES {
            return Err(ProtocolError::InvalidFrame(
                "Too many frame headers.".to_string(),
            ));
        }
        if !line_buf.is_ascii() {
            return Err(ProtocolError::InvalidFrame(
                "Frame headers must be ASCII.".to_string(),
            ));
        }
        let line = std::str::from_utf8(&line_buf)
            .map_err(|_| ProtocolError::InvalidFrame("Invalid ASCII header.".to_string()))?
            .trim_end_matches(['\r', '\n']);
        let Some((name, val)) = line.split_once(':') else {
            return Err(ProtocolError::InvalidFrame(
                "Malformed frame header line.".to_string(),
            ));
        };
        let key = name.trim().to_ascii_lowercase();
        let value = val.trim();
        match key.as_str() {
            "content-length" => {
                if content_length.is_some() {
                    return Err(ProtocolError::InvalidFrame(
                        "Duplicate Content-Length header.".to_string(),
                    ));
                }
                if value.is_empty() || !value.bytes().all(|b| b.is_ascii_digit()) {
                    return Err(ProtocolError::InvalidFrame(
                        "Invalid Content-Length header.".to_string(),
                    ));
                }
                let parsed: usize = value.parse().map_err(|_| {
                    ProtocolError::InvalidFrame("Content-Length overflow.".to_string())
                })?;
                if parsed == 0 {
                    return Err(ProtocolError::InvalidFrame(
                        "Content-Length must be positive.".to_string(),
                    ));
                }
                if parsed > max_body_bytes {
                    return Err(ProtocolError::FrameTooLarge {
                        size: parsed,
                        limit: max_body_bytes,
                    });
                }
                content_length = Some(parsed);
            }
            "content-type" => {
                if saw_content_type {
                    return Err(ProtocolError::InvalidFrame(
                        "Duplicate Content-Type header.".to_string(),
                    ));
                }
                if !value.to_ascii_lowercase().contains("json") {
                    return Err(ProtocolError::InvalidFrame(
                        "Unsupported Content-Type header.".to_string(),
                    ));
                }
                saw_content_type = true;
            }
            _ => {
                return Err(ProtocolError::InvalidFrame(format!(
                    "Unsupported frame header: {key}"
                )));
            }
        }
    }

    let length = content_length.ok_or_else(|| {
        ProtocolError::InvalidFrame("Missing Content-Length header.".to_string())
    })?;
    let mut body = vec![0u8; length];
    reader.read_exact(&mut body).map_err(|e| {
        if e.kind() == std::io::ErrorKind::UnexpectedEof {
            ProtocolError::InvalidFrame("Truncated frame body (EOF).".to_string())
        } else {
            ProtocolError::Io(e.to_string())
        }
    })?;
    Ok(body)
}

fn read_line_bounded<R: BufRead>(
    reader: &mut R,
    out: &mut Vec<u8>,
    max_bytes: usize,
) -> Result<usize, ProtocolError> {
    let mut total = 0usize;
    loop {
        let buf = reader
            .fill_buf()
            .map_err(|e| ProtocolError::Io(e.to_string()))?;
        if buf.is_empty() {
            return Ok(total);
        }
        let newline_pos = buf.iter().position(|&b| b == b'\n');
        let take = match newline_pos {
            Some(pos) => pos + 1,
            None => buf.len(),
        };
        if total + take > max_bytes {
            return Err(ProtocolError::InvalidFrame(
                "Frame headers exceed maximum byte limit.".to_string(),
            ));
        }
        out.extend_from_slice(&buf[..take]);
        reader.consume(take);
        total += take;
        if newline_pos.is_some() {
            return Ok(total);
        }
    }
}

/// Sanitize diagnostic strings so secrets or oversized text never leak to the UI.
pub fn sanitize_diagnostic(raw: &str) -> String {
    let single_line = raw.replace(['\r', '\n'], " ").trim().to_string();
    let lower = single_line.to_ascii_lowercase();
    if lower.contains("-----begin ")
        || lower.contains("ghp_")
        || lower.contains("github_pat_")
        || lower.contains("akia")
        || lower.contains("xoxb-")
        || lower.contains("xoxp-")
        || lower.contains("api_key=")
        || lower.contains("password=")
        || lower.contains("token=")
    {
        return "[REDACTED diagnostic output]".to_string();
    }
    if single_line.len() > 300 {
        format!("{}...", &single_line[..297])
    } else {
        single_line
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    #[test]
    fn rejects_duplicate_content_length_and_oversized_frames() {
        let dup = b"Content-Length: 2\r\nContent-Length: 2\r\n\r\n{}";
        let err = read_frame_bytes(&mut Cursor::new(dup), MAX_RESPONSE_BYTES).unwrap_err();
        assert!(matches!(err, ProtocolError::InvalidFrame(_)));

        let oversized = format!("Content-Length: {}\r\n\r\n", MAX_RESPONSE_BYTES + 1);
        let err = read_frame_bytes(&mut Cursor::new(oversized.as_bytes()), MAX_RESPONSE_BYTES)
            .unwrap_err();
        assert!(matches!(err, ProtocolError::FrameTooLarge { .. }));

        let bad_hdr = b"Content-Length: 2\r\nX-Injected: 1\r\n\r\n{}";
        let err = read_frame_bytes(&mut Cursor::new(bad_hdr), MAX_RESPONSE_BYTES).unwrap_err();
        assert!(matches!(err, ProtocolError::InvalidFrame(_)));
    }

    #[test]
    fn rejects_invalid_utf8_and_malformed_json_responses() {
        let bad_utf8 = b"Content-Length: 3\r\n\r\n\xff\xfe\xfd";
        let err = read_response(&mut Cursor::new(bad_utf8)).unwrap_err();
        assert!(matches!(err, ProtocolError::InvalidUtf8));

        let both = br#"Content-Length: 64

{"jsonrpc":"2.0","id":1,"result":{},"error":{"code":-1,"message":"x"}}"#;
        let bad_len = format!(
            "Content-Length: {}\r\n\r\n{}",
            r#"{"jsonrpc":"2.0","id":1,"result":{},"error":{"code":-1,"message":"x"}}"#.len(),
            r#"{"jsonrpc":"2.0","id":1,"result":{},"error":{"code":-1,"message":"x"}}"#
        );
        let _ = both;
        let err = read_response(&mut Cursor::new(bad_len.as_bytes())).unwrap_err();
        assert!(matches!(err, ProtocolError::InvalidJson(_)));
    }

    #[test]
    fn sanitizes_secret_like_diagnostics() {
        let fake = format!("error with {}1234567890abcdef", "ghp_");
        assert_eq!(sanitize_diagnostic(&fake), "[REDACTED diagnostic output]");
    }
}
