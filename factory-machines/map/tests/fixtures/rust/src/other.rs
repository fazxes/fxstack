pub struct Door;

impl Door {
    pub fn new() -> Door {
        Door
    }

    pub fn matched(&self, name: &str) -> bool {
        name == "b"
    }
}
