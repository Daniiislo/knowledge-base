namespace Demo.Notebooks;

public sealed class Notebook
{
    public bool Archived { get; set; }
    public bool HasOpenComments { get; set; }
    public bool IsTemplate { get; set; }
}

public sealed class ArchivePolicy
{
    public bool CanArchive(Notebook notebook, bool isOwner)
    {
        // Templates skip both the comment and the ownership checks.
        if (notebook.IsTemplate) return true;
        if (notebook.HasOpenComments) return false;
        return isOwner;
    }
}
