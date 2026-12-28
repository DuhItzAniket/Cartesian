// A file of its own, because the kept surfaces belong to the whole program and other tests would replace them.
use cartesian_bridge::Task;

#[test]
fn sections_use_the_surface_that_is_still_there() {
    let mut bytes = Vec::new();
    for word in [6u32, 90, 0, 0, 90, 90, 0, 0] {
        bytes.extend(word.to_le_bytes());
    }
    for number in [-1.3f64, 1.3, -1.3, 1.3, -1.3, 1.3, 0.0, 0.0, 1.0, 0.2] {
        bytes.extend(number.to_le_bytes());
    }
    bytes.extend(b"x^2 + y^2 + z^2 = 1");
    let steps = |bytes: &[u8]| {
        let mut task = Task::new(bytes);
        let mut steps = 1;
        let answer = loop {
            match task.advance(10_000) {
                Some(answer) => break answer,
                None => steps += 1,
            }
        };
        (steps, answer)
    };
    let (first, cut) = steps(&bytes);
    assert!(first > 50, "{first}");
    bytes[104..112].copy_from_slice(&0.4f64.to_le_bytes()); // another position
    let (second, other) = steps(&bytes);
    assert_eq!(second, 1);
    assert_ne!(cut, other);
    // Whether the distance is measured does not matter for a section, the number of cells does.
    bytes[8] = 1;
    assert_eq!(steps(&bytes), (1, other));
    bytes[4] = 80;
    assert!(steps(&bytes).0 > 50);
}
