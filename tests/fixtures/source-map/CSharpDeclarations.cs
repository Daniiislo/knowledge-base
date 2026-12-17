namespace Demo
{
    namespace Shapes
    {
        public interface IShape
        {
            int Area { get; }
            void Render();
        }

        public struct Point
        {
            private int x, y;
            public Point(int value) { x = y = value; }
        }

        public record Label(string Text);
        public enum Axis { Horizontal, Vertical }
        public delegate void Draw();

        public partial class Canvas
        {
            public int Size { get; set; }
            public event System.Action? Changed;
            public class Brush { public int Width { get; set; } }

            public void Paint()
            {
                int localOnly = 0;
            }
        }
    }
}
