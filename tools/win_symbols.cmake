# v1.3.1 Windows: debug information next to the optimised release build, for reading crash records
# (MLCrash writes module + offset; the .pdb turns them into function names). Kept as a CI artifact only.
set(CMAKE_MSVC_DEBUG_INFORMATION_FORMAT "Embedded" CACHE STRING "/Z7 (works with ccache)")
set(CMAKE_EXE_LINKER_FLAGS "/DEBUG:FULL /OPT:REF /OPT:ICF" CACHE STRING "pdb, optimised")
