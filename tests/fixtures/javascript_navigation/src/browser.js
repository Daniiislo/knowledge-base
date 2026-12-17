function start() {
    function render() { return window.document.title; }
    render();
}
(function boot() { start(); })();
