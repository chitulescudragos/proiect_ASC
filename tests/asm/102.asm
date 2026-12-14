.section .rodata
format: .asciz "z = %ld\n"

.text
.globl aduna, iteratie, main

aduna:
    movl  4(%esp), %eax
    addl  8(%esp), %eax
    ret

iteratie:
    pushl %ebp
    movl  %esp, %ebp
    movl  8(%ebp), %ecx
    movl  12(%ebp), %edx
    pushl (%edx)
    pushl (%ecx)
    call  aduna

    movl  8(%ebp), %ecx
    movl  12(%ebp), %edx
    pushl (%edx)
    popl  (%ecx)
    movl  %eax, (%edx)
    leave
    ret

.equ n, -4
.equ x, -8
.equ y, -12
.equ z, -16

main:
    pushl %ebp
    movl  %esp, %ebp
    subl  $20, %esp
    pushl %esi

    movl  $5, n(%ebp)
    movl  $1, x(%ebp)
    movl  $1, y(%ebp)
    movl  $2, %esi
pas:
    cmpl  n(%ebp), %esi
    jge   rezultat
    leal  y(%ebp), %edx
    leal  x(%ebp), %ecx
    pushl %edx
    pushl %ecx
    call  iteratie
    addl  $8, %esp
    incl  %esi
    jmp   pas

rezultat:
    movl  y(%ebp), %eax
    movl  %eax, z(%ebp)
    pushl z(%ebp)
    pushl $format
    call  printf
    addl  $8, %esp

    popl  %esi
    xorl  %eax, %eax
    leave
    ret
