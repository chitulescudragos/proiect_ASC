.section .rodata
        .balign 4
table:  .long caz_0, caz_1, caz_2, caz_3

.data
fptr:   .long aduna_unu
ptr_vec: .long dubleaza

.text
.globl main
.hidden aduna_unu
.hidden dubleaza

aduna_unu:
    incl %eax
    ret

dubleaza:
    addl %eax, %eax
    ret

main:
    movl $5, %eax
    movl $aduna_unu, %edx
    call *%edx

    leal ptr_vec, %ebx
    call *(%ebx)

    call *fptr

    movl $2, %ecx
    cmpl $3, %ecx
    ja   implicit
    jmp  *table(,%ecx,4)

caz_0:
    addl $10, %eax
    jmp  sfarsit
caz_1:
    addl $20, %eax
    jmp  sfarsit
caz_2:
    movl $sfarsit, %edx
    addl $30, %eax
    jmp  *%edx
caz_3:
    addl $40, %eax
    jmp  sfarsit
implicit:
    xorl %eax, %eax

sfarsit:
    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
