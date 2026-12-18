; ===========================================================================
; Phone Control Hub — Assembly backend (Core API reference implementation)
; ===========================================================================
; This is a REFERENCE implementation of the Core API (docs/API.md) in x86-64
; assembly for Linux (NASM syntax). It is deliberately minimal — a teaching
; artifact showing how the Core API maps onto raw system calls, not a tool
; you should prefer over the C/C++/Rust controllers.
;
; What it does:
;   * builds an `adb` command line from its own argv
;   * execve()'s the real `adb` binary (never links ADB internals)
;   * supports the minimal command set: devices | info | apps | tap | key
;
; Build & run (Linux x86-64, NASM + GNU ld):
;   nasm -f elf64 adbasm.asm -o adbasm.o
;   ld adbasm.o -o adbctl
;   ./adbctl devices
;   ./adbctl info -s emulator-5554
;   ./adbctl tap -s emulator-5554 540 1200
;   ./adbctl key -s emulator-5554 4
;
; Exit codes: 0 = success (adb's own exit code is propagated),
;             2 = usage error, 127 = adb not found.
; ===========================================================================

BITS 64
default rel

%define SYS_read     0
%define SYS_write    1
%define SYS_execve   59
%define SYS_exit     60

%define STDIN        0
%define STDOUT       1
%define STDERR       2

%define EXIT_USAGE   2

section .rodata
    ; ---- strings (all NUL-terminated) -------------------------------------
    adb_bin:        db "adb", 0
    dash_s:         db "-s", 0
    shell_arg:      db "shell", 0

    cmd_devices:    db "devices", 0
    cmd_info:       db "getprop", 0
    cmd_apps:       db "pm list packages -f", 0
    fmt_tap:        db "input tap ", 0
    fmt_key:        db "input keyevent ", 0

    err_usage:      db "usage: adbctl <devices|info|apps|tap|key> [-s SERIAL] [ARGS...]", 10
    err_usage_len:  equ $ - err_usage
    err_serial:     db "error: this command requires -s SERIAL", 10
    err_serial_len: equ $ - err_serial

    ; scratch space for composed shell commands (tap/key)
section .bss
    cmdbuf:         resb 256
    argv_buf:       resq 12            ; room for: adb -s serial shell cmd NULL (8) + slack

section .data
    ; mutable copies of format fragments appended into cmdbuf
    tap_prefix:     db "input tap ", 0
    key_prefix:     db "input keyevent ", 0

section .text
    global _start

; ---------------------------------------------------------------------------
; _start: parse argv, dispatch on the command word, exec adb.
;   argv[0] = program, argv[1] = command, argv[2..] = "-s SERIAL" + args
; ---------------------------------------------------------------------------
_start:
    ; ---- argc check --------------------------------------------------------
    mov     rdi, [rsp]                ; argc
    cmp     rdi, 2
    jl      .usage

    ; ---- scan argv[2..] for "-s" → r12 = serial (0 if absent) -------------
    mov     r12, 0                    ; serial = NULL
    mov     rbx, [rsp + 16]           ; argv[2] (skip argv[0], argv[1])
    mov     r13, [rsp]                ; argc
    mov     r14, 2                    ; index
.scan:
    cmp     r14, r13
    jge     .scan_done
    mov     rax, [rsp + 8 + r14*8]    ; argv[i]
    cmp     word [rax], "-s"          ; "-s\0" → 0x0073 2D as word? "-s" = 0x2D 0x73
    jne     .next
    ; match "-s": serial = argv[i+1]
    mov     r12, [rsp + 16 + r14*8]   ; argv[i+1]
    add     r14, 2
    jmp     .scan
.next:
    inc     r14
    jmp     .scan
.scan_done:

    ; ---- dispatch on argv[1] ----------------------------------------------
    mov     rsi, [rsp + 16]           ; argv[1] = command
    lea     rdi, [rel cmd_devices]
    call    strcmp
    test    eax, eax
    jz      .do_devices

    mov     rsi, [rsp + 16]
    lea     rdi, [rel cmd_info]       ; command word "info" → getprop
    ; note: we compare against the *word* "info", not the shell command
    jmp     .check_info

; --- hand-rolled strcmp: rdi/rsi → eax (0 if equal) -------------------------
strcmp:
    xor     eax, eax
.loop:
    movzx   ecx, byte [rdi]
    movzx   edx, byte [rsi]
    cmp     cl, dl
    jne     .diff
    test    cl, cl
    jz      .equal                    ; both NUL
    inc     rdi
    inc     rsi
    jmp     .loop
.diff:
    sub     ecx, edx
    mov     eax, ecx
    ret
.equal:
    xor     eax, eax
    ret

; ---------------------------------------------------------------------------
; Each branch builds argv for execve("adb", [...], NULL) then jumps to exec_adb
; ---------------------------------------------------------------------------
.do_devices:
    ; argv = ["adb", "devices", NULL]
    lea     rax, [rel adb_bin]
    mov     [rel argv_buf + 0*8], rax
    lea     rax, [rel cmd_devices]
    mov     [rel argv_buf + 1*8], rax
    mov     qword [rel argv_buf + 2*8], 0
    jmp     exec_adb

; --- info: needs serial ----------------------------------------------------
.check_info:
    ; build "getprop" command
    mov     rsi, [rsp + 16]
    lea     rdi, [rel word_info]
    call    strcmp
    test    eax, eax
    jz      .do_getprop

    mov     rsi, [rsp + 16]
    lea     rdi, [rel word_apps]
    call    strcmp
    test    eax, eax
    jz      .do_apps

    mov     rsi, [rsp + 16]
    lea     rdi, [rel word_tap]
    call    strcmp
    test    eax, eax
    jz      .do_tap

    mov     rsi, [rsp + 16]
    lea     rdi, [rel word_key]
    call    strcmp
    test    eax, eax
    jz      .do_key

    jmp     .usage

word_info:  db "info", 0
word_apps:  db "apps", 0
word_tap:   db "tap", 0
word_key:   db "key", 0

; --- common "adb -s SERIAL shell <command>" builder -------------------------
; r15 = pointer to the shell command string (in cmdbuf or .rodata)
; requires r12 = serial
build_shell_argv:
    test    r12, r12
    jz      .no_serial
    lea     rax, [rel adb_bin]
    mov     [rel argv_buf + 0*8], rax
    lea     rax, [rel dash_s]
    mov     [rel argv_buf + 1*8], rax
    mov     [rel argv_buf + 2*8], r12
    lea     rax, [rel shell_arg]
    mov     [rel argv_buf + 3*8], rax
    mov     [rel argv_buf + 4*8], r15
    mov     qword [rel argv_buf + 5*8], 0
    ret

.do_getprop:
    lea     r15, [rel cmd_info]       ; "getprop"
    call    build_shell_argv
    jmp     exec_adb

.do_apps:
    lea     r15, [rel cmd_apps]       ; "pm list packages -f"
    call    build_shell_argv
    jmp     exec_adb

.do_tap:
    ; compose "input tap <x> <y>" from argv[3], argv[4] into cmdbuf
    call    need_serial
    lea     rdi, [rel cmdbuf]
    lea     rsi, [rel tap_prefix]
    call    strcpy
    ; append x
    mov     rax, [rsp + 8 + 3*8]      ; argv[3]
    lea     rdi, [rel cmdbuf]
    mov     rsi, rax
    call    strcat
    lea     rdi, [rel cmdbuf]
    lea     rsi, [rel space]
    call    strcat
    mov     rax, [rsp + 8 + 4*8]      ; argv[4]
    lea     rdi, [rel cmdbuf]
    mov     rsi, rax
    call    strcat
    lea     r15, [rel cmdbuf]
    call    build_shell_argv
    jmp     exec_adb

.do_key:
    ; compose "input keyevent <code>" from argv[3]
    call    need_serial
    lea     rdi, [rel cmdbuf]
    lea     rsi, [rel key_prefix]
    call    strcpy
    mov     rax, [rsp + 8 + 3*8]      ; argv[3]
    lea     rdi, [rel cmdbuf]
    mov     rsi, rax
    call    strcat
    lea     r15, [rel cmdbuf]
    call    build_shell_argv
    jmp     exec_adb

space: db " ", 0

; ---------------------------------------------------------------------------
; string helpers
; ---------------------------------------------------------------------------
; strcpy(rdi=dst, rsi=src): copy src into dst, return end of dst in rdi
strcpy:
.loop:
    movzx   eax, byte [rsi]
    mov     [rdi], al
    test    al, al
    jz      .done
    inc     rdi
    inc     rsi
    jmp     .loop
.done:
    ret

; strcat(rdi=dst(existing string), rsi=src): append src at end of dst
strcat:
    ; find end of dst
.endloop:
    cmp     byte [rdi], 0
    je      .append
    inc     rdi
    jmp     .endloop
.append:
    movzx   eax, byte [rsi]
    mov     [rdi], al
    test    al, al
    jz      .done
    inc     rdi
    inc     rsi
    jmp     .append
.done:
    ret

; ---------------------------------------------------------------------------
; error helpers
; ---------------------------------------------------------------------------
.need_serial:
.no_serial:
    mov     edi, STDERR
    lea     rsi, [rel err_serial]
    mov     edx, err_serial_len
    mov     eax, SYS_write
    syscall
    mov     edi, EXIT_USAGE
    jmp     exit

.usage:
    mov     edi, STDERR
    lea     rsi, [rel err_usage]
    mov     edx, err_usage_len
    mov     eax, SYS_write
    syscall
    mov     edi, EXIT_USAGE
    jmp     exit

need_serial:
    test    r12, r12
    jnz     .ok
    jmp     .no_serial
.ok:
    ret

; ---------------------------------------------------------------------------
; exec_adb: execve("adb", argv_buf, NULL) — adb's exit code becomes ours.
; ---------------------------------------------------------------------------
exec_adb:
    lea     rdi, [rel adb_bin]
    lea     rsi, [rel argv_buf]
    xor     edx, edx                  ; envp = NULL
    mov     eax, SYS_execve
    syscall
    ; execve only returns on failure (e.g. adb not on PATH)
    mov     edi, 127
    jmp     exit

exit:
    mov     eax, SYS_exit
    syscall
