// Windows GUI entry point. Resolve the bundled interpreter relative to this EXE.
#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR args, int show) {
    wchar_t path[32768];
    DWORD length = GetModuleFileNameW(NULL, path, ARRAYSIZE(path));
    if (length && length < ARRAYSIZE(path) - 32) {
        wchar_t *name = wcsrchr(path, L'\\');
        if (name) {
            wcscpy(name + 1, L"runtime\\pythonw.exe");
            wchar_t command[] = L"pythonw.exe -m backend.desktop";
            STARTUPINFOW startup = { .cb = sizeof(startup) };
            PROCESS_INFORMATION child = {0};
            if (CreateProcessW(path, command, NULL, NULL, FALSE, 0, NULL, NULL, &startup, &child)) {
                CloseHandle(child.hThread);
                CloseHandle(child.hProcess);
                return 0;
            }
        }
    }
    MessageBoxW(NULL, L"Extract the entire ZIP before opening Church View. Keep the runtime folder next to the application.",
                L"Church View", MB_ICONERROR);
    return 1;
}
