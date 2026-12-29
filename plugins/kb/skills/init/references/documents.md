# Use a document folder

A KB has one document folder. A parent folder covers several.

- **New folder:** when the user chooses `docs/references/`, create it, say what to put there, and stop until they call the command again.
- **What can be read:** run `kb check-documents --repo "<Git root>" --folder "<folder>"`. Tell the user which files will not be read, why, and what to do. Offer `git add` for the files under `not_in_git`, because a build reads only tracked files inside a project. Files and folders under `ignored_by_git` are left out on purpose; mention them only when they seem to belong to the documents.
- **PDF:** ask for the folder of an installed Poppler and add `--poppler`. Mention what the conversion reports as lost, and that text inside images, colors and highlighting are lost without a report. A document that depends on them needs a Markdown version by hand. A PDF that was replaced is noticed only by a date later than that of its Markdown version.
- **Private folder outside the project:** say once that the originals stay there, but rules taken from them will appear in `docs/kb`, where everyone with access to the project can read them. Ask whether readers may see the names of the files; without a clear yes they stay hidden. This holds for the whole KB, also for areas that are added later.
- **Another folder later:** changing `document_root` in the plan makes every document count as removed and added, so all rules that cite documents are checked again. For a few new files, copying them into the present folder costs less. Let the user choose.
