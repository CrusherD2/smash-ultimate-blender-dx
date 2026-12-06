"""A shared layered (eye) material must rebuild its Solid preview when the visible mesh has a different uvSet."""
from pathlib import Path
from unittest.mock import patch

fixture = Path(__file__).with_name('test_solid_material_preview_blender.py')
exec(compile(fixture.read_text().split('links = [')[0], str(fixture), 'exec'))
scene = bpy.context.scene
# A second expression mesh with the same material whose uvSet reads the transparent half of the overlay.
other = obj.copy()
other.data = mesh.copy()
other.name = 'Blink expression'
scene.collection.objects.link(other)
for loop, xy in zip(other.data.uv_layers['uvSet'].data, ((0, 0), (1, 0), (1, 1), (0, 1))):
    loop.uv = (xy[0] * .5, xy[1])
other.data.update()
# An identical copy may reuse the warmed image.
twin = obj.copy()
twin.data = mesh.copy()
twin.name = 'Identical expression'
scene.collection.objects.link(twin)


def pixel():
    return tuple(round(float(v), 3) for v in preview._pixels(mat.node_tree.nodes[preview.NODE].image)[4, 2, :3])


def show(target):
    for item in (obj, other, twin):
        item.hide_set(item is not target)
    bpy.context.view_layer.update()


with patch.object(eye, '_solid_texture_viewport_open', return_value=True):
    show(obj)
    preview._load(None)
    for _ in range(3):
        bpy.context.view_layer.update()
        preview.sync(scene)
    assert pixel() == (0.0, 0.0, 1.0), pixel()
    show(other)
    preview.sync(scene, frame_changed=True)
    switched = pixel()
    preview._load(None)
    preview.sync(scene)
    assert switched == pixel() == (1.0, 0.0, 0.0), (switched, pixel())
    show(obj)
    preview.sync(scene)
    with patch.object(preview, '_publish', wraps=preview._publish) as published:
        show(twin)
        preview.sync(scene, frame_changed=True)
        assert published.call_count == 0, published.call_count
    assert pixel() == (0.0, 0.0, 1.0), pixel()
print('SOLID SHARED MATERIAL UV SWITCH PASSED')
