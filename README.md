# atelier-3d
Claude skill + Studio viewer for precise, part-based 3D modelling

## Licence

Atelier's own code is under the [MIT License](LICENSE).

Atelier builds its models with [Sculta](https://github.com/wrong-nebula/sculta), a separate project
under the GNU General Public License v3.0 or later (GPL-3.0-or-later). Sculta's code is not in this
repository: npm downloads it.

A built Studio folder (`exports/<model>/studio/`) does contain a copy of Sculta's engine, in
`vendor/sculta/`, with its licence and a link to its source. If you give that folder to someone or
host it on a website, follow the GPL for the package as a whole: keep those files in it, and make
the matching source code available.
