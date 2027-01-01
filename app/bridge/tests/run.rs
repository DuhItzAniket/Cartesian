use cartesian_bridge::*;

fn request(job: u8) -> Vec<u8> {
    let mut out = vec![0; 32];
    out[0] = job;
    out
}

/// Until there are runs, the page gets a reason, whatever it asks for and however short the request is.
#[test]
fn what_is_missing_is_said() {
    for job in 21..=26 {
        for length in [4, 32] {
            let bytes = answer(&request(job)[..length]);
            assert_eq!(bytes[..4], LAYOUT.to_le_bytes());
            assert_eq!(bytes[4..8], (ErrorKind::Internal as u32).to_le_bytes());
            assert!(
                std::str::from_utf8(&bytes[8..])
                    .unwrap()
                    .contains("cannot simulate")
            );
        }
    }
}

/// A text that cannot be read is an answer in JSON alone, as for a formula.
#[test]
fn a_system_is_answered_like_a_formula() {
    let mut request = request(20);
    request.extend("x'' = -x".bytes());
    let text = String::from_utf8(answer(&request)).unwrap();
    assert!(
        text.starts_with("{\"ok\":false,") && text.contains("\"line\":null,"),
        "{text}"
    );
}

/// The answer does not depend on whether the request is done at once or in steps.
#[test]
fn runs_go_through_the_steps() {
    let mut task = Task::new(&request(22));
    assert_eq!(task.advance(1), Some(answer(&request(22))));
    assert_eq!(answer_unless(&request(22), &|| true, &|_| {}), None);
}
