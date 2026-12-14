.section .rodata
format:     .asciz "%llu\n"
mesaj:      .asciz "Introduceți un întreg între 0 și 93."

.text
.globl main
main:
    pushl %ebx
    pushl %esi
    pushl %edi

    xorl %esi, %esi

sari_spatii:
    call getchar
    cmpl $32, %eax
    je sari_spatii
    cmpl $9, %eax
    je sari_spatii
    cmpl $'+', %eax
    jne prima_cifra
    call getchar

prima_cifra:
    subl $'0', %eax
    cmpl $9, %eax
    ja invalid

cifra:
    imull $10, %esi
    addl %eax, %esi
    cmpl $93, %esi
    ja invalid

    call getchar
    subl $'0', %eax
    cmpl $9, %eax
    jbe cifra
    addl $'0', %eax

dupa_numar:
    cmpl $10, %eax
    je fibonacci
    cmpl $-1, %eax
    je fibonacci
    cmpl $32, %eax
    je spatiu
    cmpl $9, %eax
    je spatiu
    cmpl $13, %eax
    jne invalid
spatiu:
    call getchar
    jmp dupa_numar

fibonacci:
    xorl %eax, %eax
    xorl %edx, %edx
    testl %esi, %esi
    jz afiseaza

    incl %eax
    xorl %edi, %edi
    xorl %ebx, %ebx
    decl %esi
    jz afiseaza

pas:
    addl %eax, %edi
    adcl %edx, %ebx
    xchgl %eax, %edi
    xchgl %edx, %ebx
    decl %esi
    jnz pas

afiseaza:
    subl $4, %esp
    pushl %edx
    pushl %eax
    pushl $format
    call printf
    addl $16, %esp
    xorl %eax, %eax
    jmp iesire

invalid:
    subl $12, %esp
    pushl $mesaj
    call puts
    addl $16, %esp
    movl $1, %eax

iesire:
    popl %edi
    popl %esi
    popl %ebx
    ret
