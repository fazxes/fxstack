pub mod other;

pub struct Gate {
    open: bool,
}

impl Gate {
    pub fn new(open: bool) -> Gate {
        Gate { open }
    }

    pub fn matched(&self, name: &str) -> bool {
        self.open && !name.is_empty()
    }
}

pub fn check(g: &Gate) -> bool {
    g.matched("a") && other::Door::new().matched("b")
}

macro_rules! both {
    ($g:expr) => {
        $g.matched("x")
    };
}

pub fn via_macro(g: &Gate) -> bool {
    both!(g)
}

pub fn takes(f: fn(&Gate) -> bool, g: &Gate) -> bool {
    f(g)
}

pub fn passes(g: &Gate) -> bool {
    takes(check, g)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn gate_matches() {
        let g = Gate::new(true);
        assert!(g.matched("y"));
    }
}
