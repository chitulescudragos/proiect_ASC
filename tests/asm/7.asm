.text
.globl main
main:
    movl $0, %eax
    movb $1, %al
    movl %eax, %ebx

    movl $0, %eax
    movb $1, %ah

rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $0x80
