# VIS meshes in the Outliner

Duplicate VIS mesh pieces are a good candidate for collapsible Outliner groups. A future implementation can use child collections while keeping the meshes parented to their armature. Reparenting under empties requires model import, export, visibility drivers, the Facial Picker, and other mesh consumers to agree on how to find those pieces.

Keep grouping explicit and reversible. Test it on a saved model with duplicate VIS names. Group and ungroup it, play visibility keys, and verify that export includes the same meshes, subindices, and material assignments.
