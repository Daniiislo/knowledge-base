using System;

namespace Demo.Calls
{
    public class Worker
    {
        public Worker() { }
        public Worker(int count) { }
        public void Hint() { }
        public void Hint(int count) { }
        public void Hint(string text) { }
        public void Record(int count) { }
    }

    public class Runner
    {
        private void Finish() { }
        private static void Log(int count) { }

        public void Run(Worker worker, int count, string text)
        {
            Finish();
            this.Finish();
            Log(count);
            worker?.Hint();
            worker?.Hint(1);
            worker.Hint(count);
            worker.Hint(text);
            worker.Record(2);
            Later(count);
            void Later(int value)
            {
                worker.Hint(value);
                Finish();
            }
            int Recurse(int value)
            {
                if (value == 0) return 0;
                return Recurse(value);
            }
            Recurse(count);
            {
                void Inside() { Finish(); }
                Inside();
            }
        }

        public void Shadow(Action Finish)
        {
            Finish();
            this.Finish();
        }
    }
}
