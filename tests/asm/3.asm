.data
mic:    .byte 1
        .balign 2
x:      .word 15
y:      .single 23.74
unitati: .long 1
mare:   .quad 0x0102030405060708
litere: .ascii "String"
str:    .asciz "String"

.bss
suma:   .space 4

.text
.globl main
main:
    movzwl x, %eax
    addl unitati, %eax
    movl %eax, suma

rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $0x80
