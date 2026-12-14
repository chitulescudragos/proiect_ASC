.section .rodata
format: .asciz "%ld "

.text
.globl proc, main

proc:
    pushl %ebp
    movl  %esp, %ebp
    pushl 8(%ebp)
    pushl $format
    call  printf

    movl  8(%ebp), %eax
    testl %eax, %eax
    jz    gata
    decl  %eax
    movl  %eax, (%esp)
    call  proc
gata:
    leave
    ret

main:
    pushl %ebp
    movl  %esp, %ebp
    subl  $4, %esp
    pushl $5
    call  proc
    movl  $10, (%esp)
    call  putchar
    xorl  %eax, %eax
    leave
    ret
