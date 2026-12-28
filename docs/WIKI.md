# Wikis

Every repository can have a wiki: pages in Markdown, in a Git repository of its own. This says where it lives, who may do what with it, and how its files are named.

## Where it is

**A wiki is a row in the table `repositories`** whose `wiki_of` is the number of the repository that it belongs to. Its directory is one like any other, `repositories/<k[0..2]>/<k>.git`. So everything that works by the number of a repository works for a wiki without knowing of it:

| What | How a wiki gets it |
|---|---|
| Pushes: recorded before they are confirmed, quarantine, limits, what a forced push replaced is kept | `bs.pushes`, by number |
| Packing, by the worker too, and checks | `bs.maintenance` and `doctor` go through all rows |
| Backup, `backup verify` and restore | The directories come from the table |
| Large files with Git LFS | `bs.lfs`, by number. The switch and the limits are those of the repository |
| Deleting for good | The same step, the wiki before its repository |

Nothing about the directories or the format of a backup changed for this. The alternatives were a directory beside each repository, which backup, restore, packing, `doctor` and purging would each have had to learn, and a branch in the repository itself, which wikis from Forgejo and Gitea do not have and which everybody would clone.

**What a wiki has in common with its repository, triggers of the database keep the same:** owner, name, private or public, archived, and what Git LFS and the limit of a commit say. They also delete the wiki with its repository, and bring it back with it. Nothing else in the program writes these columns of a wiki, so nothing can forget to.

**It is no repository for anybody who asks for one.** Its name ends with `.wiki`, which no repository may be called. Lists, searches, counts and addresses with a number leave it out: `wiki_of IS NULL` is in every condition of `bs.access`, and `bs.repositories` answers its number as a missing one.

**There is none until somebody writes.** The first page or the first push makes it. Whoever may only read is told that there is nothing. The first push also chooses the format of its objects and its branch, as with a repository.

## Git

`https://<server>/<owner>/<repo>.wiki.git`, and the same over SSH. Earlier names of the repository lead there too. It works as every repository does, with one difference: **a push to a wiki does nothing else.** It starts no workflow, closes no issue, links to none, calls no webhook and does not count as work of the person. In the record of events, everything about a wiki has `wiki.` before its kind, so whoever looks for `push` finds only those to repositories.

## Who may do what

`bs.access.decide` turns reading and writing the wiki's repository into two actions on the repository that it belongs to:

| Who | May read | May write |
|---|---|---|
| May read the repository | Yes | Only if the wiki is editable by everyone, and only signed in |
| May write to the repository | Yes | Yes |
| Token | With the right to read repositories, and for this repository | With the right to write them |
| Job of a workflow | As its rights for `contents` say, for its own repository | The same. Never because the wiki is editable by everyone |

An archived repository has a wiki that nobody writes to. **If the wiki is off, or is somewhere else, it is as if there were none:** pages, API and Git answer as for a repository that does not exist, also to its owner. What is in it stays. A private repository's wiki answers exactly as a missing one does.

## Deleting

Whoever administers the repository can delete the wiki alone. It can come back for 30 days, as a repository can. If there is a new one by then, the two change places, so nothing gets lost.
