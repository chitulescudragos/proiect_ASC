.data
mic:
    .byte 1
    .balign 2
x:
    .word 15
y:
    .single 23.74
unitati:
    .long 1
mare:
    .quad 72623859790382856
litere:
    .ascii "String"
str:
    .asciz "String"
.bss
suma:
    .space 4
.text
.globl main
main:
    movzwl x, %eax
    addl unitati, %eax
    movl %eax, suma
rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $128
