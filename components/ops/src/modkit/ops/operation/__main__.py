"""``python -m modkit.ops.operation <command> <folder>``: check, build, page or sheet an Operation folder
(``modkit.ops.operation.folder``)."""
import sys

from modkit.ops.operation.folder import main

sys.exit(main())
