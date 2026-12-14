.data
vals: .long -5, 0, 5, 12, 12

.text
.globl main
main:
    movl vals, %eax
    movl vals+8, %ebx
    cmpl %ebx, %eax
    jc  L_c
    jnc L_nc
L_c:
    jnae L_nae
L_nc:
    jnbe L_nbe
L_nae:
    cmpl %eax, %eax
    jz  L_z
    jnz L_nz
L_z:
    jpe L_pe
L_nz:
    jpo L_po
L_pe:
    cmpl %ebx, %eax
    jnge L_nge
L_po:
    jnle L_nle
L_nge:
    jo  L_o
    jno L_no
L_o:
    js  L_s
L_no:
    jns L_nle
L_s:
L_nbe:
L_nle:
    cmpl %ebx, %eax
    sete  %cl
    setne %ch
    setl  %dl
    setge %dh
    setb  %al
    setae %ah
    movzbl %cl, %ecx

    movl $10, %eax
    movl $20, %edx
    cmpl %edx, %eax
    cmovl %edx, %eax
    cmovg %eax, %edx
    cmove %ecx, %eax
    cmovne %edx, %ecx
    cmova %eax, %edx
    cmovb %edx, %eax

    movl $3, %ecx
    jecxz dupa_bucle
bucla1:
    nop
    loop bucla1

    movl $2, %ecx
    xorl %eax, %eax
bucla2:
    cmpl $0, %eax
    loope bucla2

    movl $2, %ecx
bucla3:
    cmpl $1, %eax
    loopne bucla3

dupa_bucle:
    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
