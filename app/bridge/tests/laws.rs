use cartesian_bridge::*;

/// Until there is a search, the page gets a reason.
#[test]
fn what_is_missing_is_said() {
    let mut request = vec![0; 32 + 16 * 5];
    (request[0], request[16]) = (9, 5);
    let bytes = answer(&request);
    assert_eq!(bytes[..4], LAYOUT.to_le_bytes());
    assert_eq!(bytes[4..8], (ErrorKind::Internal as u32).to_le_bytes());
    assert!(
        std::str::from_utf8(&bytes[8..])
            .unwrap()
            .contains("cannot search for laws")
    );
}
