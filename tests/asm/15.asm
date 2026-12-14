.text
.globl main
main:
    movl $5, %eax
    movl $-3, %ebx
    cmpl %ebx, %eax

    movl $0, %ecx
    jl fara_semn
    movl $1, %ecx

fara_semn:
    movl $0, %edx
    jb rezultat
    movl $1, %edx

rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $0x80
