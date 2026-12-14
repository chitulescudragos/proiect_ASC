.data
n:          .long 6

.section .rodata
format:     .asciz "%u\n"
mesaj:      .asciz "Factorialul nu încape în EAX."

.text
.globl main
main:
    movl n, %eax
    movl %eax, %ecx
    movl $1, %eax
    cmpl $1, %ecx
    jbe rezultat

inmulteste:
    mull %ecx
    jc depasire
    decl %ecx
    cmpl $1, %ecx
    ja inmulteste

rezultat:
    subl $4, %esp
    pushl %eax
    pushl $format
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret

depasire:
    subl $8, %esp
    pushl $mesaj
    call puts
    addl $12, %esp
    movl $1, %eax
    ret
