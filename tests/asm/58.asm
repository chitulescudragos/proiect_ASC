.data
n:          .long -36

.section .rodata
format:     .asciz "%u -%u\n"
mesaj:      .asciz "Orice întreg nenul divide 0."

.text
.globl main
main:
    pushl %ebx
    pushl %esi
    pushl %edi

    movl n, %esi
    testl %esi, %esi
    jz n_nul
    jns inceput
    negl %esi

inceput:
    movl $1, %ebx
    subl $4, %esp

incearca:
    movl %esi, %eax
    xorl %edx, %edx
    divl %ebx
    cmpl %eax, %ebx
    ja gata
    testl %edx, %edx
    jnz urmator
    movl %eax, %edi

    pushl %ebx
    pushl %ebx
    pushl $format
    call printf
    addl $12, %esp

    cmpl %ebx, %edi
    je gata
    pushl %edi
    pushl %edi
    pushl $format
    call printf
    addl $12, %esp

urmator:
    incl %ebx
    jmp incearca

gata:
    addl $4, %esp
    jmp iesire

n_nul:
    subl $12, %esp
    pushl $mesaj
    call puts
    addl $16, %esp

iesire:
    popl %edi
    popl %esi
    popl %ebx
    xorl %eax, %eax
    ret
