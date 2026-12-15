.globl main
.data
    .byte 1
    .balign 2
L0:
    .word 15
    .float 23.739999771118164
L1:
    .long 1
    .quad 72623859790382856
    .ascii "String"
    .asciz "String"
.bss
L2:
    .space 4
.text
main:
    movzwl L0, %eax
    addl L1, %eax
    movl %eax, L2
    movl $1, %eax
    movl $0, %ebx
    int $128
