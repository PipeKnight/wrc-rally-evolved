### Changes since v1.0.2

On Windows, when Direct3D 12 uses the older FXC shader compiler, startup now skips shaders for unused resolutions. Switching to another scale manually for the first time may take longer. Auto still prepares its fallback to 1×. DXC, Vulkan and Metal keep their existing behavior.

The setup now looks for the vector programs in every edition of the disc. Before, only `SCES-53247` was prepared; other editions, such as the French `SCES-53680`, compiled theirs while you drove. The setup takes several minutes longer for them. I do not have such a disc myself: the search was tried with `SCES-53247` treated as unknown.
