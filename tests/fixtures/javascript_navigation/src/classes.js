class Base {}
class Child extends Base {
    field = 1;
    constructor() { super(); }
    go() { return this?.save(); }
    save() { return this.field; }
}
const child = new Child();
child?.go();
const safe = () => child.go?.();
function shadow({run = safe}) { return run(); }
