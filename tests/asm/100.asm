.bss
x:          .space 4
.section .rodata
citire:     .asciz "%ld"
afisare:    .asciz "%ld\n"
eroare:     .asciz "Se cere -1073741825 <= x <= 1073741822."

.text
.globl g, f, main

g:
    movl  4(%esp), %eax
    incl  %eax
    ret

f:
    pushl %ebp
    movl  %esp, %ebp
    subl  $4, %esp
    pushl 8(%ebp)
    call  g
    addl  %eax, %eax
    leave
    ret

main:
    pushl %ebp
    movl  %esp, %ebp
    pushl $x
    pushl $citire
    call  scanf
    addl  $8, %esp
    cmpl  $1, %eax
    jne   invalid
    cmpl  $-1073741825, x
    jl    invalid
    cmpl  $1073741822, x
    jg    invalid

    subl  $4, %esp
    pushl x
    call  f
    addl  $8, %esp
    pushl %eax
    pushl $afisare
    call  printf
    xorl  %eax, %eax
    leave
    ret
invalid:
    subl  $4, %esp
    pushl $eroare
    call  puts
    movl  $1, %eax
    leave
    ret
