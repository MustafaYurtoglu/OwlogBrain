//! Rust-owned, short-lived, single-use approval tokens for desktop mutations.
//!
//! Follows ADR-004/005: every mutating action must first pass through a read-only
//! preview, which issues a cryptographically random Rust approval token bound to
//! the exact action, canonical project path, project ID, normalized parameters,
//! and preview digest. Tokens are single-use, short-lived, and never trusted from
//! Python or frontend state alone.

use crate::worker::WorkerError;
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::sync::{Mutex, MutexGuard};
use std::time::{Duration, Instant};

pub const DEFAULT_APPROVAL_TTL: Duration = Duration::from_secs(120);
const MAX_PENDING_APPROVALS: usize = 32;

#[derive(Debug, Clone)]
struct PendingApproval {
    action: String,
    canonical_project_path: String,
    project_id: String,
    normalized_params_digest: String,
    preview_digest: String,
    expires_at: Instant,
}

pub struct ApprovalManager {
    ttl: Duration,
    pending: Mutex<HashMap<String, PendingApproval>>,
    mutation_lock: Mutex<()>,
}

impl Default for ApprovalManager {
    fn default() -> Self {
        Self::new()
    }
}

impl ApprovalManager {
    pub fn new() -> Self {
        Self::with_ttl(DEFAULT_APPROVAL_TTL)
    }

    pub fn with_ttl(ttl: Duration) -> Self {
        Self {
            ttl,
            pending: Mutex::new(HashMap::new()),
            mutation_lock: Mutex::new(()),
        }
    }

    /// Serialize mutating desktop RPC commands so conflicting writes cannot race.
    pub fn mutation_guard(&self) -> Result<MutexGuard<'_, ()>, WorkerError> {
        self.mutation_lock.lock().map_err(|_| {
            WorkerError::new(
                "MUTATION_LOCK_POISONED",
                "Desktop approval coordinator lock was interrupted.",
                "Restart OwlogBrain and retry the action.",
                vec![],
            )
        })
    }

    /// Compute a canonical SHA-256 digest of normalized enrollment parameters.
    pub fn enrollment_params_digest(share_with: Option<&str>) -> String {
        let mut hasher = Sha256::new();
        hasher.update(b"owlog-enroll-v1|share_with=");
        if let Some(id) = share_with {
            hasher.update(id.trim().as_bytes());
        }
        hex_encode(&hasher.finalize())
    }

    /// Compute a canonical SHA-256 digest of arbitrary typed JSON parameters.
    pub fn params_digest(domain: &str, payload: &serde_json::Value) -> String {
        let mut hasher = Sha256::new();
        hasher.update(domain.as_bytes());
        hasher.update(b"|");
        hasher.update(canonical_json(payload).as_bytes());
        hex_encode(&hasher.finalize())
    }

    /// Issue a new short-lived single-use approval token bound to exact preview details.
    pub fn issue(
        &self,
        action: &str,
        canonical_project_path: &str,
        project_id: &str,
        normalized_params_digest: &str,
        preview_digest: &str,
    ) -> Result<(String, u64), WorkerError> {
        let mut raw = [0u8; 32];
        getrandom::fill(&mut raw).map_err(|_| {
            WorkerError::new(
                "APPROVAL_RNG_ERROR",
                "Unable to generate a secure confirmation token.",
                "Retry the preview.",
                vec![],
            )
        })?;
        let token = hex_encode(&raw);
        let now = Instant::now();
        let expires_at = now + self.ttl;

        let mut map = self.pending.lock().map_err(|_| {
            WorkerError::new(
                "APPROVAL_LOCK_POISONED",
                "Approval state lock was interrupted.",
                "Restart OwlogBrain.",
                vec![],
            )
        })?;

        // Prune expired entries and enforce bounded memory.
        map.retain(|_, entry| entry.expires_at > now);
        if map.len() >= MAX_PENDING_APPROVALS {
            if let Some(oldest_key) = map
                .iter()
                .min_by_key(|(_, entry)| entry.expires_at)
                .map(|(k, _)| k.clone())
            {
                map.remove(&oldest_key);
            }
        }

        map.insert(
            token.clone(),
            PendingApproval {
                action: action.to_string(),
                canonical_project_path: canonical_project_path.to_string(),
                project_id: project_id.to_string(),
                normalized_params_digest: normalized_params_digest.to_string(),
                preview_digest: preview_digest.to_string(),
                expires_at,
            },
        );

        Ok((token, self.ttl.as_secs().max(1)))
    }

    /// Atomically consume and validate a single-use approval token.
    ///
    /// Always removes the token on lookup so replays and tampering attempts
    /// cannot reuse or probe a token.
    pub fn consume(
        &self,
        token: &str,
        action: &str,
        canonical_project_path: &str,
        project_id: &str,
        normalized_params_digest: &str,
        preview_digest: &str,
    ) -> Result<(), WorkerError> {
        let trimmed = token.trim();
        if trimmed.len() != 64 || !trimmed.bytes().all(|b| b.is_ascii_hexdigit()) {
            return Err(WorkerError::new(
                "APPROVAL_INVALID",
                "Confirmation token is missing or invalid.",
                "Review the project preview again before confirming.",
                vec![],
            ));
        }

        let mut map = self.pending.lock().map_err(|_| {
            WorkerError::new(
                "APPROVAL_LOCK_POISONED",
                "Approval state lock was interrupted.",
                "Restart OwlogBrain.",
                vec![],
            )
        })?;

        let now = Instant::now();
        let entry = map.remove(trimmed).ok_or_else(|| {
            WorkerError::new(
                "APPROVAL_INVALID",
                "This confirmation has already been used, cancelled, or is no longer valid.",
                "Select the project folder again to review a fresh preview.",
                vec![],
            )
        })?;

        // Prune any other expired tokens opportunistically.
        map.retain(|_, item| item.expires_at > now);

        if now > entry.expires_at {
            return Err(WorkerError::new(
                "APPROVAL_EXPIRED",
                "This confirmation preview expired before it was applied.",
                "Review a fresh preview and confirm again.",
                vec![],
            ));
        }

        let matches = entry.action == action
            && entry.canonical_project_path == canonical_project_path
            && entry.project_id == project_id
            && entry.normalized_params_digest == normalized_params_digest
            && entry.preview_digest == preview_digest;

        if !matches {
            return Err(WorkerError::new(
                "APPROVAL_MISMATCH",
                "The requested action no longer matches the approved preview.",
                "Review a fresh preview before confirming.",
                vec![],
            ));
        }

        Ok(())
    }

    /// Invalidate a pending token when the user cancels a preview dialog.
    pub fn cancel(&self, token: &str) -> bool {
        let trimmed = token.trim();
        if trimmed.is_empty() {
            return false;
        }
        self.pending
            .lock()
            .map(|mut map| map.remove(trimmed).is_some())
            .unwrap_or(false)
    }

    /// Invalidate all pending approval tokens (e.g., on engine restart).
    pub fn clear_all(&self) {
        if let Ok(mut map) = self.pending.lock() {
            map.clear();
        }
    }
}

fn canonical_json(val: &serde_json::Value) -> String {
    match val {
        serde_json::Value::Object(map) => {
            let mut keys: Vec<&String> = map.keys().collect();
            keys.sort();
            let mut parts = Vec::with_capacity(keys.len());
            for k in keys {
                let encoded_k = serde_json::to_string(k).unwrap_or_default();
                parts.push(format!("{encoded_k}:{}", canonical_json(&map[k])));
            }
            format!("{{{}}}", parts.join(","))
        }
        serde_json::Value::Array(items) => {
            let parts: Vec<String> = items.iter().map(canonical_json).collect();
            format!("[{}]", parts.join(","))
        }
        other => serde_json::to_string(other).unwrap_or_default(),
    }
}

fn hex_encode(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for &b in bytes {
        out.push(HEX[(b >> 4) as usize] as char);
        out.push(HEX[(b & 0x0f) as usize] as char);
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn single_use_token_succeeds_once_and_rejects_replay() {
        let mgr = ApprovalManager::new();
        let digest = ApprovalManager::enrollment_params_digest(None);
        let preview = "a".repeat(64);
        let (token, ttl) = mgr
            .issue("project.enroll.apply", "/tmp/demo", "path-1111222233334444", &digest, &preview)
            .expect("issue token");
        assert_eq!(token.len(), 64);
        assert_eq!(ttl, 120);

        mgr.consume("invalid", "project.enroll.apply", "/tmp/demo", "path-1111222233334444", &digest, &preview)
            .expect_err("short token rejected");

        mgr.consume(&token, "project.enroll.apply", "/tmp/demo", "path-1111222233334444", &digest, &preview)
            .expect("first consume succeeds");

        let replay = mgr
            .consume(&token, "project.enroll.apply", "/tmp/demo", "path-1111222233334444", &digest, &preview)
            .unwrap_err();
        assert_eq!(replay.code, "APPROVAL_INVALID");
    }

    #[test]
    fn expired_token_is_rejected() {
        let mgr = ApprovalManager::with_ttl(Duration::from_millis(15));
        let digest = ApprovalManager::enrollment_params_digest(None);
        let preview = "b".repeat(64);
        let (token, _) = mgr
            .issue("project.enroll.apply", "/tmp/demo", "path-1111222233334444", &digest, &preview)
            .expect("issue");
        std::thread::sleep(Duration::from_millis(35));
        let err = mgr
            .consume(&token, "project.enroll.apply", "/tmp/demo", "path-1111222233334444", &digest, &preview)
            .unwrap_err();
        assert_eq!(err.code, "APPROVAL_EXPIRED");
    }

    #[test]
    fn parameter_tampering_is_rejected_and_invalidates_token() {
        let mgr = ApprovalManager::new();
        let digest = ApprovalManager::enrollment_params_digest(None);
        let tampered_digest = ApprovalManager::enrollment_params_digest(Some("path-9999888877776666"));
        let preview = "c".repeat(64);

        let (token, _) = mgr
            .issue("project.enroll.apply", "/tmp/demo", "path-1111222233334444", &digest, &preview)
            .expect("issue");
        let err = mgr
            .consume(&token, "project.enroll.apply", "/tmp/demo", "path-1111222233334444", &tampered_digest, &preview)
            .unwrap_err();
        assert_eq!(err.code, "APPROVAL_MISMATCH");

        // Even with original params, token is burned after tampering attempt.
        let retry = mgr
            .consume(&token, "project.enroll.apply", "/tmp/demo", "path-1111222233334444", &digest, &preview)
            .unwrap_err();
        assert_eq!(retry.code, "APPROVAL_INVALID");
    }

    #[test]
    fn cancel_invalidates_pending_token() {
        let mgr = ApprovalManager::new();
        let digest = ApprovalManager::enrollment_params_digest(None);
        let preview = "d".repeat(64);
        let (token, _) = mgr
            .issue("project.enroll.apply", "/tmp/demo", "path-1111222233334444", &digest, &preview)
            .expect("issue");
        assert!(mgr.cancel(&token));
        assert!(!mgr.cancel(&token));
        let err = mgr
            .consume(&token, "project.enroll.apply", "/tmp/demo", "path-1111222233334444", &digest, &preview)
            .unwrap_err();
        assert_eq!(err.code, "APPROVAL_INVALID");
    }

    #[test]
    fn clear_all_invalidates_pending_tokens_on_restart() {
        let mgr = ApprovalManager::new();
        let digest = ApprovalManager::enrollment_params_digest(None);
        let preview = "e".repeat(64);
        let (token, _) = mgr
            .issue("project.enroll.apply", "/tmp/demo", "path-1111222233334444", &digest, &preview)
            .expect("issue");
        mgr.clear_all();
        let err = mgr
            .consume(&token, "project.enroll.apply", "/tmp/demo", "path-1111222233334444", &digest, &preview)
            .unwrap_err();
        assert_eq!(err.code, "APPROVAL_INVALID");
    }
}
