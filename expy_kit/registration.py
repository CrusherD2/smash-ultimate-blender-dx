import bpy


def unregister_class(cls):
    """Unregister cls if it is registered.

    Unregistering stops at the first class that is already gone, so one
    missing class used to leave every class after it registered, and the
    add-on could not be enabled again in the same session.
    """
    if getattr(cls, 'is_registered', False):
        bpy.utils.unregister_class(cls)
