Aratasi
=======

![Aratasi](aratasi/branding/png/lockup_on_dark.png)

**Make it new.** Aratasi is a free and open source 3D creation suite by
**Xplosion Studio**, forked from [Blender](https://www.blender.org) 5.2 LTS.

It opens and saves ordinary `.blend` files and keeps the `bpy` Python API, so
scenes and add-ons carry over.

Aratasi is an independent project. It is not affiliated with or endorsed by the
Blender Foundation. "Blender" is a trademark of the Blender Foundation.

Contributing
------------

Help is welcome, and a first change need not be code. See [CONTRIBUTING.md](CONTRIBUTING.md): most of aratasi runs on
an ordinary Blender 5.2, without compiling anything.
Start with a [good first issue](https://github.com/Esodi/aratasi/contribute), or ask in
[Discussions](https://github.com/Esodi/aratasi/discussions).

Cloning
-------

This fork does not hold Git LFS files, so clone with `GIT_LFS_SKIP_SMUDGE=1`
and let `make update` fetch them from Blender's servers.

Building
--------

Aratasi builds the same way Blender does; follow the
[Blender build instructions](https://developer.blender.org/docs/handbook/building_blender/)
using this repository. `make update` fetches large files from Blender's servers
when the fork does not hold them.

Staying up to date with Blender
-------------------------------

`upstream` is `https://github.com/blender/blender.git`. The base is the
`v5.2.6` tag; merge newer 5.2 LTS tags into the `aratasi` branch.

Branding
--------

See [aratasi/branding](aratasi/branding/README.md).

License
-------

Aratasi, like Blender, is licensed as a whole under the GNU General Public
License, Version 3. Individual files may have a different but compatible
license. Copyright remains with the Blender Authors and contributors.
See [COPYING](COPYING).
