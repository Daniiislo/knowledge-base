// Synthetic source-map fixture. No application code is executed.
using Demo.Live;
using Demo.Archive;

namespace Demo.Live
{
    public class Coach
    {
        public void Hint() { }
        public void Record(int count) { }
    }
}

namespace Demo.Archive
{
    public class Mentor
    {
        public void Hint() { }
    }

    public class BusyCoach
    {
        public void Hint() { }
        public void Hint(int level) { }
    }
}

namespace Demo.App
{
    public class Session
    {
        public void Run(Coach coach, Demo.Archive.Mentor mentor, BusyCoach busy)
        {
            coach.Hint();             // Inferred through a file-level using.
            mentor.Hint();            // Inferred through a qualified type name.
            busy.Hint();              // The zero-argument overload is unique.
            coach.Record(1);          // The argument's known type selects Record(int).
            Finish();                 // Lexical bare call to the private member.
            coach?.Hint();            // Conditional static target; execution remains optional.
            void Later() { coach.Hint(); } // Not attributed to Run.
            System.Action deferred = () => coach.Hint(); // Not attributed to Run.
        }

        public void Run(Demo.Archive.Mentor coach)
        {
            coach.Hint();             // Same receiver spelling, another overload and target.
        }

        private void Finish() { }

        public class Nested
        {
            public void Hint() { }   // Owned by Nested, not Session.
        }
    }
}
