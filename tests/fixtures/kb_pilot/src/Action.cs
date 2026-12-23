namespace Demo.Notebooks;

public sealed class ArchiveAction
{
    private readonly ArchivePolicy _policy;

    public ArchiveAction(ArchivePolicy policy) => _policy = policy;

    // A denied request reports a result instead of changing the notebook.
    public string Execute(Notebook notebook, bool isOwner)
    {
        if (!_policy.CanArchive(notebook, isOwner)) return "denied";
        notebook.Archived = true;
        return "archived";
    }
}
